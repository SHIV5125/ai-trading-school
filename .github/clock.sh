#!/bin/bash
# Which jobs should start now? Prints their file names. Used by workflows/clock.yml. Each job looks itself whether its result is there already.
# Moments (seconds since 1970) can be given for a test, then every line begins with the moment.
export TZ=UTC
look() {
  local HOUR=$(( $1 / 3600 % 24 )) DAY LEFT=$(( (14400 - $1 % 14400) / 60 )) # minutes until the 4-hour candle closes
  printf -v DAY '%(%d)T' "$1"
  # The clock ticks about every 31 minutes, so a window of 38 minutes is always hit. A run needs about 5 minutes.
  if [ $LEFT -ge 12 ] && [ $LEFT -lt 50 ]; then echo "$2ai-traders.yml"; fi
  if [ $HOUR -ge 6 ] && [ $HOUR -lt 21 ]; then echo "$2contest.yml"; fi
  if [ $((10#$DAY)) -le 4 ] && [ $HOUR -ge 21 ]; then echo "$2evolve.yml"; fi
}
if [ $# = 0 ]; then look "$(date +%s)" ""; else for MOMENT; do look "$MOMENT" "$MOMENT "; done; fi
