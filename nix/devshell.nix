{ config, ... }:
{
  perSystem =
    {
      config,
      pkgs,
      ...
    }:
    {
      treefmt = {
        projectRootFile = "flake.nix";
        programs.nixfmt.enable = true;
        # no ruff-format: bot/ and friends are upstream code, reformatting
        # them would conflict on every upstream merge
      };

      devShells.default = pkgs.mkShell {
        name = "mltb-devshell";
        inputsFrom = [ config.pre-commit.devShell ];
        packages = with pkgs; [
          python312
          uv
          ruff
          just
          # bot runtime deps, for running the bot straight from the shell
          aria2
          rclone
          ffmpeg
          p7zip
          qbittorrent-nox
        ];
        shellHook = ''
          echo 1>&2 "🐍: $(python --version)"
        '';
      };
    };
}
