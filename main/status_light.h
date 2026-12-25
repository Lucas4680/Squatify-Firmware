// The RGB light on the front panel (one SK6805, driven by the RMT unit).
//
// With the PC app connected, the app chooses the colour. Without it, the
// light breathes softly in white, or in red when the amplifier did not
// start.

#pragma once

#include <stdbool.h>
#include <stdint.h>

#include "esp_err.h"

esp_err_t status_light_init(void);

// Colour chosen by the PC app. Shown for as long as the app is connected.
void status_light_set_rgb(uint8_t r, uint8_t g, uint8_t b);

// Something is wrong with the amplifier.
void status_light_set_fault(bool fault);
