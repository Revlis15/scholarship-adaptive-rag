for arm in $PLAN; do
  case "$arm" in E-G021|E-G023|E-G024|E-G001|E-G002|E-G003|E-G005) ;; *) finish INVALID_ARM ;; esac
  [ "$(left)" -gt 900 ] || finish DEADLINE
  # Same pinned weights for every arm: move them once, the stage step re-hashes every file.
  mkdir -p "$W/models/$arm"
  for prev in "$W"/models/E-*; do [ "$prev" != "$W/models/$arm" ] && [ -d "$prev/model" ] && mv "$prev/model" "$W/models/$arm/model"; done
  run_c "stage-$arm-$T0" 900 "$arm" stage_e_gen.py stage || finish STAGE_FAILED
  run_c "run-$arm-$T0" "$(left)" "$arm" stage_e_gen.py run || finish GENERATION_FAILED
  [ "$(free -m | awk '/Mem:/{print $7}')" -gt 48000 ] || finish MEMORY_NOT_RECOVERED
  say "$arm complete, $(left)s remaining, est USD $(awk -v s=$(( $(date +%s) - T0 )) 'BEGIN{print s*0.676/3600}')"
done
finish COMPLETE
