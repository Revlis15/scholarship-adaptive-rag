for arm in $PLAN; do
  case "$arm" in
    G010A|G010B|G010C|G010D) ;;
    G010E) [ "$(left)" -gt 7300 ] || finish DEFERRED_BUDGET ;;
    *) finish INVALID_ARM ;;
  esac
  [ "$(left)" -gt 600 ] || finish DEADLINE
  run_c "stage-$arm-$T0" 1200 "$arm" v3.py stage || finish STAGE_FAILED
  run_c "run-$arm-$T0" "$(left)" "$arm" v3.py run || finish GENERATION_FAILED
  free -m
  [ "$(free -m | awk '/Mem:/{print $7}')" -gt 48000 ] || finish MEMORY_NOT_RECOVERED
  elapsed=$(( $(date +%s) - T0 ))
  awk -v seconds="$elapsed" 'BEGIN {print seconds,seconds*0.676/3600}' > "$W/logs/$arm.cost"
  put "$W/logs/$arm.cost" "vm/$arm.$T0.cost"
  say "$arm complete, $(left)s remaining"
done
finish COMPLETE
