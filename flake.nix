{
  description = "Logical Devices Home Assistant integration";

  inputs.nixpkgs.url = "github:NixOS/nixpkgs/nixos-unstable";

  outputs =
    { self, nixpkgs }:
    let
      supportedSystems = [
        "x86_64-linux"
        "aarch64-linux"
      ];
      forAllSystems = nixpkgs.lib.genAttrs supportedSystems;
    in
    {
      devShells = forAllSystems (
        system:
        let
          pkgs = nixpkgs.legacyPackages.${system};
        in
        {
          default = pkgs.mkShell {
            packages = with pkgs; [
              git
              mypy
              nixd
              nixfmt
              python314
              ruff
              uv
            ];
            shellHook = ''
              export UV_PROJECT_ENVIRONMENT="$PWD/.venv"
              echo "Logical Devices dev shell (Python $(python --version 2>&1))"
              echo "Run 'uv sync' once, then the formatter, linter, type checker, and tests."
            '';
          };
        }
      );

      checks = forAllSystems (
        system:
        let
          pkgs = nixpkgs.legacyPackages.${system};
          source = builtins.path {
            path = ./.;
            name = "logical-devices-source";
          };
          check =
            name: command:
            pkgs.runCommand name
              {
                nativeBuildInputs = [
                  pkgs.python314
                  pkgs.ruff
                  pkgs.mypy
                ];
              }
              ''
                cd ${source}
                export RUFF_NO_CACHE=true
                ${command}
                touch $out
              '';
        in
        {
          format = check "logical-devices-format" "ruff format --check .";
          lint = check "logical-devices-lint" "ruff check .";
        }
      );
    };
}
