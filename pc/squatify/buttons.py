"""The button test: python -m squatify --buttons

Says for every press that reaches the speaker's chip how good the contact was.
For finding bad solder joints, wires and buttons.
"""

import queue
import time

from .link import SHORTEST_PRESS, Link, good_contact

BUTTONS = {
    "prev": "top 1, previous", "play": "top 2, play", "next": "top 3, next",
    "front1": "front 1, shuffle", "front2": "front 2, loop", "front3": "front 3, like",
    "front4": "front 4, record", "knob": "knob",
}


def verdict(held, closed):
    if closed is None:                      # older firmware does not say
        return "arrived"
    if good_contact(held, closed):
        return "good"
    if held < SHORTEST_PRESS:
        return f"bad contact, only for {max(held, 1)} ms"
    return f"bad contact, only closed for {closed} % of the time"


def listen(link, results):
    ask_at = time.monotonic() + 4
    while True:
        if not link.connected and time.monotonic() > ask_at:
            ask_at = float("inf")
            print("  No connection to the speaker yet. Is it plugged in, and no other program using it?",
                  flush=True)
        try:
            event = link.events.get(timeout=0.3)
        except queue.Empty:
            continue
        if event[0] == "contact" and event[1] in BUTTONS:
            _, name, held, closed = event
            results[name].append(verdict(held, closed))
            print(f"  {BUTTONS[name]:<18}{len(results[name]):>4}   {results[name][-1]}", flush=True)
        elif event[0] == "knob":
            print(f"  {'knob':<18}       turned {'right' if event[1] > 0 else 'left'}", flush=True)


def test(port):
    results = {name: [] for name in BUTTONS}
    link = Link(port)

    print("\nPress every button ten times, not too fast. Each press should give one line that\n"
          "says good. Ctrl+C ends the test.\n", flush=True)
    link.start()
    try:
        listen(link, results)
    except KeyboardInterrupt:
        pass
    finally:
        link.stop()

    print("\n  Button             presses   with a bad contact")
    for name, title in BUTTONS.items():
        count = len(results[name])
        bad = "unknown" if "arrived" in results[name] else sum(r != "good" for r in results[name])
        print(f"  {title:<18}{count:>8}   {bad if count else 'nothing arrived'}")
    if any("arrived" in result for result in results.values()):
        print("\nThe speaker has older firmware, which cannot say how good the contacts are.")
    print("\nWhat to do about a bad button: see Buttons in pc/README.md")
