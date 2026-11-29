"""Initialize private runtime directories without fabricating provenance."""
RUNTIME = ("backups", "candidates", "configurations", "transactions", "recon", "simulations")

def initialize_runtime(root):
    for name in RUNTIME:
        path = root / name
        if path.is_symlink():
            raise ValueError(f"Runtime directory must not be a symlink: {path}")
        path.mkdir(mode=0o700, exist_ok=True)

def fresh_install(root):
    # Any existing runtime evidence prevents treating missing provenance as normal.
    return all(not (root / name).exists() or not any((root / name).iterdir()) for name in RUNTIME)
