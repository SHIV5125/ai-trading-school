#!/bin/bash
# Which jobs should start now? Prints their file names. Used by workflows/clock.yml. Each job looks itself whether its result is there already,
# only the evolving brain does not when it is started this way, so that is looked up here.
# Moments (seconds since 1970) can be given for a test, then every line begins with the moment and nothing is looked up.
export TZ=UTC
look() {
  local HOUR=$(( $1 / 3600 % 24 )) DAY LEFT=$(( (14400 - $1 % 14400) / 60 )) # minutes until the 4-hour candle closes
  printf -v DAY '%(%d)T' "$1"
  # The clock ticks about every 31 minutes, so every round is started twice: the second run waits, and decides when the first one failed.
  # Even with an hour between two ticks no round is left out. A run waits itself until 15 minutes before the close, and needs about 5 minutes.
  if [ $LEFT -ge 12 ] && [ $LEFT -lt 75 ]; then echo "$2ai-traders.yml"; fi
  if [ $HOUR -ge 6 ] && [ $HOUR -lt 21 ]; then echo "$2contest.yml"; fi
  if [ $((10#$DAY)) -le 4 ] && [ $HOUR -ge 21 ]; then echo "$2evolve.yml"; fi
}
graded() { # Was the evolving brain graded this month, or is that going on now? Without an answer from GitHub: no.
  local LAST BUSY
  LAST=$(gh api "repos/$GITHUB_REPOSITORY/commits/evolution" --jq .commit.committer.date) || return 1
  [ "${LAST:0:7}" = "$(date +%Y-%m)" ] && return 0
  BUSY=$(gh api "repos/$GITHUB_REPOSITORY/actions/workflows/evolve.yml/runs?per_page=30" --jq '[.workflow_runs[] | select(.status != "completed")] | length') || return 1
  [ "$BUSY" != 0 ]
}
if [ $# = 0 ]; then
  for JOB in $(look "$(date +%s)" ""); do
    if [ "$JOB" = evolve.yml ] && graded; then continue; fi
    echo "$JOB"
  done
else for MOMENT; do look "$MOMENT" "$MOMENT "; done; fi
