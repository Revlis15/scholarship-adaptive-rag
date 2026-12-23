W_ARM=F-G024R
[ "$PLAN" = "F-G024R F-ONLINE" ] || [ "$PLAN" = "F-G024R" ] || finish INVALID_ARM
[ "$(left)" -gt 900 ] || finish DEADLINE
run_c "stage-$W_ARM-$T0" 900 "$W_ARM" stage_f_gen.py stage || finish STAGE_FAILED
run_c "run-$W_ARM-$T0" "$(left)" "$W_ARM" stage_f_gen.py run || finish GENERATION_FAILED
if [ "$PLAN" != "F-G024R" ]; then
  # Latency and parity need the host alone: the vLLM container has exited here.
  [ "$(free -m | awk '/Mem:/{print $7}')" -gt 48000 ] || finish MEMORY_NOT_RECOVERED
  [ "$(left)" -gt 900 ] || finish DEADLINE_BEFORE_ONLINE
  run_c "stage-F-ONLINE-$T0" 600 F-ONLINE online.py stage || finish ONLINE_STAGE_FAILED
  run_c "run-F-ONLINE-$T0" "$(left)" F-ONLINE online.py run || finish ONLINE_FAILED
fi
finish COMPLETE
