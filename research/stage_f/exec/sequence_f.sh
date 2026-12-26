[ "$PLAN" = "F-ONLINE F-G024R" ] || finish INVALID_PLAN
RESERVE=1200  # seconds kept for the generation arm
# 1. Real-model parity and latency, alone on the host. Any parity failure ends the run before generation.
for n in 1 2 3; do  # a new IAM grant can take minutes to become visible
  run_c "stage-F-ONLINE-$n-$T0" 600 F-ONLINE online.py stage && break
  [ "$n" -lt 3 ] || finish ONLINE_STAGE_FAILED
  sleep 60
done
FULL=$DEADLINE; DEADLINE=$(( FULL - RESERVE ))
run_c "run-F-ONLINE-$T0" "$(left)" F-ONLINE online.py run; rc=$?
DEADLINE=$FULL
case $rc in 0|3) say "online rc=$rc";; *) finish ONLINE_FAILED;; esac
[ "$(free -m | awk '/Mem:/{print $7}')" -gt 48000 ] || finish MEMORY_NOT_RECOVERED
# 2. G024R generation
[ "$(left)" -gt 900 ] || finish DEADLINE
run_c "stage-F-G024R-$T0" 900 F-G024R stage_f_gen.py stage || finish STAGE_FAILED
run_c "run-F-G024R-$T0" "$(left)" F-G024R stage_f_gen.py run || finish GENERATION_FAILED
finish COMPLETE
