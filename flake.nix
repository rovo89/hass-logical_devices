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
      deployBarbieFor =
        system:
        let
          pkgs = nixpkgs.legacyPackages.${system};
        in
        pkgs.writeShellApplication {
          name = "deploy-barbie";
          runtimeInputs = [
            pkgs.openssh
            pkgs.rsync
          ];
          text = ''
            source_dir="custom_components/logical_devices/"
            target="''${LOGICAL_DEVICES_DEPLOY_TARGET:-barbie:/var/lib/home-assistant/custom_components/logical_devices/}"

            if [[ ! -d "$source_dir" ]]; then
              echo "Run deploy-barbie from the repository root." >&2
              exit 1
            fi

            case "$target" in
              *:*/custom_components/logical_devices/) ;;
              *)
                echo "Refusing target outside custom_components/logical_devices/: $target" >&2
                exit 1
                ;;
            esac

            rsync \
              --archive \
              --compress \
              --delete-delay \
              --exclude="*.py[co]" \
              --exclude="__pycache__/" \
              --itemize-changes \
              --rsync-path="sudo rsync" \
              "$@" \
              "$source_dir" \
              "$target"
          '';
        };
    in
    {
      apps = forAllSystems (system: {
        deploy-barbie = {
          type = "app";
          program = "${deployBarbieFor system}/bin/deploy-barbie";
          meta.description = "Deploy Logical Devices to Barbie with rsync";
        };
      });

      devShells = forAllSystems (
        system:
        let
          pkgs = nixpkgs.legacyPackages.${system};
        in
        {
          default = pkgs.mkShell {
            packages = with pkgs; [
              (deployBarbieFor system)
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
