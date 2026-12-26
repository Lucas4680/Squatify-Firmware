idf_component_register(
    SRCS
        "i2s_usb_example_main.c"
        "controls.c"
        "display.c"
        "max98390.c"
        "panel.c"
        "pc_link.c"
        "screen_check.c"
        "speaker_dsp.c"
        "status_light.c"
    INCLUDE_DIRS
        "."
        "tusb"
    REQUIRES
        esp_driver_i2s
        esp_driver_i2c
        esp_driver_gpio
        esp_driver_ledc
        esp_driver_pcnt
        esp_driver_rmt
        esp_driver_spi
        esp_new_jpeg
        esp_timer
        usb_device_uac
    EMBED_FILES
        "assets/standby.pic"
    LDFRAGMENTS
        "linker.lf"
)

# The speaker processing runs floating-point maths on every sample and has
# to finish each millisecond of audio before the next arrives. Build this
# component with -O2 whatever optimization level the project is set to (the
# ESP-IDF default, -Og, makes it several times slower).
target_compile_options(${COMPONENT_LIB} PRIVATE -O2)

# USB speaker + serial log port on the same cable.
#
# With CONFIG_USB_DEVICE_UAC_AS_PART enabled, the usb_device_uac component
# stops providing its own TinyUSB configuration and USB descriptors, and the
# ones in main/tusb are used instead. They add a serial port next to the
# audio interfaces. This follows Espressif's usb_extend_screen example.
#
# With the option disabled, nothing here applies and the device is a plain
# USB speaker with no serial port, as before.
if(CONFIG_USB_DEVICE_UAC_AS_PART)

    # Components fetched by the component manager carry an "espressif__" prefix.
    idf_build_get_property(build_components BUILD_COMPONENTS)

    if(tinyusb IN_LIST build_components)
        set(tinyusb_name tinyusb)
    else()
        set(tinyusb_name espressif__tinyusb)
    endif()

    if(usb_device_uac IN_LIST build_components)
        set(uac_name usb_device_uac)
    else()
        set(uac_name espressif__usb_device_uac)
    endif()

    idf_component_get_property(tusb_lib ${tinyusb_name} COMPONENT_LIB)
    idf_component_get_property(uac_dir ${uac_name} COMPONENT_DIR)

    # TinyUSB must see our tusb_config.h, and the audio headers it includes.
    target_include_directories(${tusb_lib} PUBLIC
        "${COMPONENT_DIR}/tusb"
        "${uac_dir}/tusb_uac")

    # The descriptors and the log port are built as part of TinyUSB.
    target_sources(${tusb_lib} PRIVATE
        "${COMPONENT_DIR}/tusb/usb_descriptors.c"
        "${COMPONENT_DIR}/tusb/usb_serial_log.c")

    # TinyUSB 0.19 has a fault on chips with two processor cores: when one core
    # starts sending just as the other one finishes, the note to send gets
    # lost. After some minutes the serial port went silent for good. The sound
    # went on, but the buttons were dead and the screen crawled.
    #
    # TinyUSB fixed it in https://github.com/hathach/tinyusb/pull/4013, but the
    # audio component does not work with a version that has it yet. Until then,
    # the same fix is made here, in a copy of the file.
    idf_component_get_property(tusb_dir ${tinyusb_name} COMPONENT_DIR)
    set(driver "${tusb_dir}/src/portable/synopsys/dwc2/dcd_dwc2.c")
    set(fixed_driver "${CMAKE_CURRENT_BINARY_DIR}/dcd_dwc2_fixed.c")

    file(READ "${driver}" code)

    set(finish
"    tsiz.value = epin->tsiz;
    if (tsiz.xfer_size == 0) {
      dwc2->diepempmsk &= ~(1 << epnum);
    }
")
    set(finish_fixed
"    usbd_spin_lock(true);
    tsiz.value = epin->tsiz;
    if (tsiz.xfer_size == 0) {
      dwc2->diepempmsk &= ~(1 << epnum);
    }
    usbd_spin_unlock(true);
")
    set(next_packet
"      // EP0 can only handle one packet. Schedule another packet to be transmitted.
      edpt_schedule_packets(rhport, epnum, TUSB_DIR_IN);
")
    set(next_packet_fixed
"      // EP0 can only handle one packet. Schedule another packet to be transmitted.
      usbd_spin_lock(true);
      edpt_schedule_packets(rhport, epnum, TUSB_DIR_IN);
      usbd_spin_unlock(true);
")
    string(FIND "${code}" "${finish}" at_finish)
    string(FIND "${code}" "${next_packet}" at_next_packet)

    if(at_finish EQUAL -1 OR at_next_packet EQUAL -1)
        message(WARNING "TinyUSB has changed: see whether it still needs the fix in main/CMakeLists.txt")
    else()
        string(REPLACE "${finish}" "${finish_fixed}" code "${code}")
        string(REPLACE "${next_packet}" "${next_packet_fixed}" code "${code}")
        file(CONFIGURE OUTPUT "${fixed_driver}" CONTENT "${code}" @ONLY)

        get_target_property(tusb_sources ${tusb_lib} SOURCES)
        list(FILTER tusb_sources EXCLUDE REGEX "/dcd_dwc2\\.c$")
        set_property(TARGET ${tusb_lib} PROPERTY SOURCES ${tusb_sources} "${fixed_driver}")
        target_include_directories(${tusb_lib} PRIVATE "${tusb_dir}/src/portable/synopsys/dwc2")
    endif()

    # app_main calls usb_serial_log_*(), which now live in the TinyUSB library.
    target_link_libraries(${COMPONENT_LIB} PRIVATE ${tusb_lib})

endif()
