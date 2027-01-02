{
  description = "Chine (fr. chiner: to hunt for treasures) collection metadata from many sources";

  inputs.nixpkgs.url = "github:NixOS/nixpkgs/nixos-26.05";

  outputs =
    { self, nixpkgs }:
    let
      systems = [
        "x86_64-linux"
        "aarch64-linux"
      ];
      forAll = f: nixpkgs.lib.genAttrs systems (system: f nixpkgs.legacyPackages.${system});
      # uv uses the Python of the shell, never a downloaded one
      uvEnv = pkgs: {
        UV_PYTHON = "${pkgs.python313}/bin/python3";
        UV_PYTHON_DOWNLOADS = "never";
      };
      # Python packages of a shell put their site-packages in PYTHONPATH, which wins over
      # the .venv of uv (pytest of nixpkgs loaded by the pytest of uv.lock): cleared. The
      # Nix tools (pre-commit...) are wrapped and do not need it.
      clearPythonPath = "unset PYTHONPATH";
      # What the pre-commit hooks call (language: system)
      hookTools = pkgs: [
        pkgs.git
        pkgs.just
        pkgs.pre-commit
        pkgs.ruff # hooks ruff-check, ruff-format
        pkgs.prettier # hook prettier (Markdown)
        pkgs.nixfmt # hook nixfmt
        pkgs.uv # hook pytest (dependencies from uv.lock)
      ];
    in
    {
      devShells = forAll (pkgs: {
        default = pkgs.mkShell {
          packages = hookTools pkgs ++ [
            pkgs.jq
            pkgs.openssl # just compose-env (random secrets)
          ];
          env = uvEnv pkgs;
          shellHook = clearPythonPath;
        };

        # Light shell of the CI (.github/workflows/pre-commit.yml): only the hook tools
        ci = pkgs.mkShellNoCC {
          packages = hookTools pkgs;
          env = uvEnv pkgs;
          shellHook = clearPythonPath;
        };
      });
    };
}
