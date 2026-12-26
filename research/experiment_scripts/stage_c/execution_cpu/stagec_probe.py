"""SL26-RP1-STAGEC-PROBE-V1: precision/kernel probe executed inside the vLLM worker via LLM.apply_model.

Lives in its own importable module (PYTHONPATH) because the worker unpickles functions by reference; a function defined
in __main__ cannot be sent (observed on VM1: PicklingError). Read-only: inspects module classes and parameter dtypes."""


def probe_model(model):
    methods, param_dtypes, param_elems = {}, {}, {}
    for _, m in model.named_modules():
        qm = getattr(m, "quant_method", None)
        if qm is not None:
            key = f"{type(m).__name__}:{type(qm).__module__}.{type(qm).__name__}"
            for attr in ("kernel", "fp8_linear", "linear_kernel", "mxfp4_backend", "backend", "use_marlin"):
                if hasattr(qm, attr):
                    key += f"|{attr}={getattr(qm, attr)!s}"[:200]
            methods[key] = methods.get(key, 0) + 1
    for _, p in model.named_parameters():
        d = str(p.dtype)
        param_dtypes[d] = param_dtypes.get(d, 0) + 1
        param_elems[d] = param_elems.get(d, 0) + int(p.numel())
    for _, b in model.named_buffers():
        d = "buffer:" + str(b.dtype)
        param_dtypes[d] = param_dtypes.get(d, 0) + 1
    return {"method_classes": methods, "param_tensors_by_dtype": param_dtypes, "param_elements_by_dtype": param_elems}
