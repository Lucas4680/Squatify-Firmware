"""Recognises the drop: the moment the bass comes back after it was held back.

A loud bass note alone is no drop. Three questions decide, 200 times per
second:

* Is there a reason to expect one? A build-up, a sudden silence, or a long
  time without any bass (_reason).
* Is this really the bass coming back, or a drum fill or a single note on the
  way there (_arrived)?
* Is it the right moment? What exactly starts at a drop differs from song to
  song, but not when: on the first beat of a bar, "the one". A bass that comes
  earlier has to wait for it (_decide).

After a jump to another place in the song there are no answers to these
questions yet. For a while, the bass coming out of nowhere is enough then
(_out_of_nowhere).

When exactly the first hit of the drop began is measured afterwards, in
Analyser._last_onset.
"""

import math

from .motion import smooth

NEVER = 99.0
STEP = 0.005        # seconds
KEPT = 400          # steps to look back at, 2 s
LOCK = 6.0          # seconds from one drop to the next, at least


class DropFinder:
    def __init__(self, rhythm, bars):
        self.rhythm, self.bars = rhythm, bars
        # The last steps: loudness, bass (both raw), and how hard hits were.
        self.louds, self.lows, self.hits = ([0.0] * KEPT for _ in range(3))
        self.strongest = 1.0            # hit in the last while, leaving out the odd one

        self.no_bass = 0.0              # how long the bass has been away
        self.bass_at = 0.0              # when the last bass note could be heard
        self.with_bass = 0.0
        self.build = 0.0                # 0 to 1: a build-up without bass
        self.tension = 0.0              # the same, but it lasts a little longer
        self.hush_from = None           # when a sudden silence began
        self.back_at = -NEVER           # and when it ended
        self.dense = 0.0                # how full the sound was lately, without gaps
        self.riser = 0.0                # by how many dB the treble went up in 8 s
        self.riser_lately = 0.0
        self.treble = [0.0] * 32        # in dB, every quarter of a second
        self.treble_sum, self.treble_count = 0.0, 0
        self.music = 0                  # quarters of a second with music

        self.last = -NEVER              # the last drop
        self.strong = 0                 # drops of the strong kind in this song
        self.waiting = None             # a bass before the one: (when the one comes, power)
        self.sure = self.firm = False   # is it clear where the one is?
        self.since = self.until = NEVER # seconds from the last one and to the next one

    def new_song(self):
        self.with_bass = self.build = self.tension = 0.0
        self.riser_lately = self.dense = 0.0
        self.no_bass = 1.5              # the pause between two songs
        self.music = self.strong = 0
        self.strongest = 1.0
        self.hush_from = self.waiting = None

    def jumped(self):
        """The music goes on at another place in the song."""
        self.music = 0                  # how the treble changed says nothing now

    # -- one step

    def step(self, a, now, rise):
        """a: the analyser with its levels. rise: how much louder everything
        became in this step. Returns None, or for a drop its power (1, or 0.5
        for the weaker kind) and the time of the one it began on, None if the
        beat is not known."""
        loud = a.fast / a.peak
        self.strongest = max(0.5, self.strongest * (1.0597 if rise > self.strongest else 0.9997))
        for kept, new in ((self.louds, loud), (self.lows, a.low_fast), (self.hits, rise / self.strongest)):
            kept.append(new)
            if len(kept) > 2 * KEPT:
                del kept[:-KEPT]
        if a.time < a.fresh:            # a new song: nobody knows yet what is loud
            self.new_song()
            return None
        self.dense = max(self.dense - 0.06 * STEP, a.slow / a.peak)
        self._follow_treble(a, loud)
        self._find_the_one(now)
        self._follow_silence(a, now, loud)

        if a.low_fast > 0.2 * a.low_peak:
            self.bass_at = now
        found = self._decide(a, now, loud)
        if found:
            self.dropped(now, found[0])
        self._follow_bass(a)
        return found

    def dropped(self, now, power):
        """There was a drop. Start over."""
        self.last = now
        self.strong += power == 1.0
        self.build = self.tension = self.no_bass = 0.0
        self.back_at = -NEVER
        self.waiting = None

    def _find_the_one(self, now):
        r, b = self.rhythm, self.bars
        self.sure = r.period > 0 and r.sure > 0.45 and b.sure > 0.55
        self.firm = self.sure and r.sure > 0.8 and b.sure > 0.8
        if self.sure:
            to_one = b.to_one(r.at(now))
            self.since, self.until = (b.length - to_one) * r.period, to_one * r.period

    def _follow_silence(self, a, now, loud):
        """Sudden silence in the middle of loud music."""
        if self.hush_from is None:
            if loud < 0.07 and a.slow > 0.35 * a.slow_peak and self.with_bass + 4 * self.tension > 0.5:
                self.hush_from = now
            return
        # Before a drop it may be a long one, up to two bars.
        longest = 1.6
        if self.sure and self.tension > 0.25:
            longest = max(longest, min(4.2, 8 * self.rhythm.period))
        if loud > 0.25 or now - self.hush_from > longest:
            if loud > 0.25 and now - self.hush_from > 0.15:
                self.back_at = now
            self.hush_from = None

    def _follow_bass(self, a):
        bass = a.low_slow / a.low_slow_peak
        if bass < 0.34:
            self.no_bass += STEP
            self.with_bass = max(0.0, self.with_bass - 2 * STEP)
        elif bass > 0.50:
            self.no_bass = 0.0
            self.with_bass = min(6.0, self.with_bass + STEP)
        # A build-up: no bass, but the rest stays busy or grows.
        treble = a.treble_slow / a.treble_peak
        aim = 0.0
        if self.no_bass > 2.0 and treble > 0.45 and a.quiet_for == 0.0:
            aim = min(1.0, (self.no_bass - 2.0) / 7.0) * min(1.0, (treble - 0.45) / 0.35)
        self.build += (aim - self.build) * (0.004 if aim > self.build else 0.03)
        self.tension = max(self.build, self.tension + (self.build - self.tension) * 0.003)

    def _follow_treble(self, a, loud):
        """Noise that rises, snares that get faster, a filter that opens: they
        all show as treble that grows and grows."""
        self.riser_lately = max(self.riser_lately - STEP, self.riser)
        self.treble_sum += a.treble
        self.treble_count += 1
        if self.treble_count < 50:
            return
        self.treble = self.treble[1:] + [20 * math.log10(self.treble_sum / 50 + 1e-5)]
        self.treble_sum, self.treble_count = 0.0, 0
        if loud > 0.04 and a.quiet_for < 0.3:
            self.music += 1
        elif a.quiet_for > 0.5:
            self.music = 0
        # The slope of the line that fits best, times the length.
        mean = sum(self.treble) / 32
        slope = sum((k - 15.5) * (v - mean) for k, v in enumerate(self.treble)) / 2728
        self.riser = 32 * slope if self.music > 40 else 0.0

    # -- is it one?

    def _reason(self, a, now, loud):
        """Whether a bass that starts now would be a drop, and how strong a
        one: 1, 0.5 or 0."""
        if now - self.back_at < 0.15 or (self.no_bass > 3.0 and self.tension > 0.25):
            return 1.0
        loudness = a.slow / a.slow_peak
        hit = max(self.hits[-6:])
        on_one = self.firm and self.since < 0.08
        # Everything back at once, as loud as it gets.
        reference = max(a.low_peak, 0.5 * a.peak)
        if a.low_fast > 0.8 * reference and (loud > 0.8 or (loud > 0.3 and a.low_fast > 0.9 * reference)):
            treble = a.treble_slow / a.treble_peak
            tense = smooth(4, 12, self.riser_lately) * smooth(0.4, 0.8, treble) * smooth(0.5, 0.7, loudness)
            if a.low_fast > 0.7 * a.peak or tense > 0.5:
                before = max(self.lows[-390:-30])
                sudden = a.low_fast > 2.5 * before and before < 0.3 * reference
                # The bass takes a moment to get loud, so the hit is over by now.
                if sudden and on_one and tense > 0.2 and max(self.hits[-22:]) > 1.0 - 0.3 * tense:
                    return 1.0
                if sudden and self._silent() and hit > 1.5 and self.riser_lately > 8:
                    return 1.0
                # After a gap in very full music.
                if on_one and hit > 1.4 and loud > 0.8 and self.dense > 0.35 \
                        and max(self.louds[-100:-12]) < 0.3 and max(self.lows[-110:-12]) < 0.3 * reference:
                    return 1.0
                # After a long break, although there was no drop before.
                if sudden and on_one and loud > 0.8 and self.no_bass > 4.7 and max(self.hits[-22:]) > 1.0:
                    return 0.5
        # The bass had only paused.
        if self.no_bass > (4.7 if self.firm and self.since < 0.11 else 5.0) and self.strong + self.with_bass > 0:
            if loudness > 0.4 or (on_one and loud > 0.8 and hit > 0.9 and self.dense > 0.35):
                return 0.5
        return 0.0

    def _out_of_nowhere(self, a, loud):
        """The loudest bass so far, with a hard hit, after two seconds with
        hardly any."""
        bass = a.low_fast
        return (self.music >= 4 and loud > 0.9 and bass > max(0.9 * a.low_peak, 1.2 * a.peak)
                and max(self.hits[-22:]) > 1.25
                and bass > 1.8 * max(self.lows[-390:-30]) and bass > 3 * max(self.lows[-200:-30]))

    def _silent(self):
        """Hardly a sound in the last quarter of a second, except right now."""
        return max(self.louds[-60:-12]) < 0.25

    def _arrived(self, a, loud, power):
        """Is this the first hit of the drop, although the bass is not up yet?
        Only asked on the one."""
        bass, hit = a.low_fast / a.low_peak, max(self.hits[-6:])
        if self.firm and self.since < 0.08 and hit > 1.0 and loud > 0.5 and bass > 0.12 and self._silent():
            return True
        if (bass > 0.3 and hit > 1.0) or (bass > 0.2 and hit > (1.4 if power == 1.0 or not self.firm else 0.5)):
            return a.low_fast > 2 * max(self.lows[-110:-12])
        return False

    def _decide(self, a, now, loud):
        # In a quiet passage "loud for a bass" can be next to nothing.
        bass_now = a.low_fast > max(0.45 * a.low_peak, 0.08 * a.peak)
        if now - self.last > LOCK and self._out_of_nowhere(a, loud) and a.just_joined:
            return 1.0, None
        if self.waiting:
            return self._wait(a, now, loud, bass_now)
        if now - self.last < LOCK:
            if bass_now and self._reason(a, now, loud):
                self.no_bass, self.back_at = 0.0, -NEVER
            return None
        power = self._reason(a, now, loud)
        if not power:
            return None

        one = now - self.since if self.sure else None
        if not bass_now:
            early = self.sure and self.since < 0.11 and self._arrived(a, loud, power)
            return (power, one) if early else None
        # After a build-up the bass has to be louder than the notes that were
        # there all along. After a silence any bass will do.
        if power == 1.0 and self.firm and now - self.back_at > 0.15 and a.low_fast < max(self.lows[-390:-30]):
            return None
        # Where the one is may be wrong. Everything at once is right then.
        all_back = loud > 0.8 and a.low_fast > max(0.8 * a.low_peak, 3 * max(self.lows[-390:-30]))
        if not self.sure or (not self.firm and all_back and max(self.hits[-6:]) > 1.0):
            return power, None
        # Straight out of a silence: that is clear enough at any time.
        hit = max(self.hits[-6:])
        off_beat = self.until > 0.9 * self.rhythm.period
        if loud > 0.4 and hit > (0.6 if off_beat else 0.9) and self._silent():
            return power, one if self.since < 0.1 else None
        if self.since < 0.15:
            return power, one
        if self.until < 0.03:
            return power, now + self.until
        # The one has just passed, with a hit, but without bass until now.
        if self.since < 0.6 * self.rhythm.period:
            k = round(self.since / STEP)
            if max(self.hits[-k - 8:-max(k - 8, 0) or None]) > 0.45:
                return power, one
        self.waiting = now + self.until, power
        return None

    def _wait(self, a, now, loud, bass_now):
        one, power = self.waiting
        if now < one + 0.008:
            return None
        if bass_now and (max(self.hits[-6:]) > 0.3 or now > one + 0.03):
            return power, one
        if max(self.hits[-6:]) > 1.0 and loud > 0.5 and a.low_fast > 0.12 * a.low_peak and self._silent():
            return power, one
        if now > one + 0.13:
            self.waiting = None
        return None
