online() {
  for n in 1 2 3; do  # a new IAM grant can take minutes to become visible
    run_c "stage-$1-$n-$T0" 600 "$1" online.py stage && break
    [ "$n" -lt 3 ] || finish ONLINE_STAGE_FAILED
    sleep 60
  done
  run_c "run-$1-$T0" "$(left)" "$1" online.py run || finish ONLINE_FAILED
  finish COMPLETE
}
case "$PLAN" in
  G-DEV-POLICY|G-T-ONLINE) online "$PLAN" ;;
  "G-T-C00 G-T-G024F")
    for arm in $PLAN; do
      [ "$(left)" -gt 600 ] || finish DEADLINE
      run_c "stage-$arm-$T0" 900 "$arm" stage_g_gen.py stage || finish STAGE_FAILED
      run_c "run-$arm-$T0" "$(left)" "$arm" stage_g_gen.py run || finish GENERATION_FAILED
    done
    finish COMPLETE ;;
  *) finish INVALID_PLAN ;;
esac
