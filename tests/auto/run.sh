#!/usr/bin/env bash
# All automatic tests, side by side (one to two minutes). They use other ports and scratch folders: no model is loaded,
# nothing of yours is touched, and the AI Kit may stay open.     bash tests/auto/run.sh
cd "$(dirname "$0")" || exit 1
source ../../env.sh
tests="${*:-$(echo test_*.py)}"          # (or only some: run.sh test_modes.py)
OUT="$(mktemp -d)"; bad=0
for t in $tests; do
  (timeout 300 "$KIT/envs/launcher/bin/python" "$t" >"$OUT/$t.log" 2>&1; echo $? >"$OUT/$t.code") &
done
wait
for t in $tests; do
  if [[ "$(cat "$OUT/$t.code")" == 0 ]]; then echo "ok      $t ($(grep -c ^PASS "$OUT/$t.log") checks)"
  else bad=1; echo "FAILED  $t"; grep -v ^PASS "$OUT/$t.log" | tail -15; fi
done
rm -rf "$OUT"
python3 "$KIT/tools/release.py" --remind          # how a change gets to the people who have the kit
exit $bad
