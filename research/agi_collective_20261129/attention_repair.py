"""Research-only Qwen2 configuration normalization, never changes checkpoint files."""
def normalize(config):
    if getattr(config, "model_type", None) != "qwen2":
        raise ValueError("unexpected model architecture")
    if getattr(config, "use_sliding_window", None) is not False:
        raise ValueError("sliding window is not explicitly disabled")
    config.sliding_window = None
    return config
