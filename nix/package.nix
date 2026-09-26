# Package the bot: uv2nix venv for dependencies + bot source in share/mltb.
# The project itself is virtual (tool.uv.package = false) - only deps are built,
# the bot source ships via PYTHONPATH so it stays identical to the repo tree
# the docker deployment runs from.
{
  inputs,
  ...
}:
{
  perSystem =
    {
      config,
      pkgs,
      lib,
      ...
    }:
    let
      root = ../.;

      workspace = inputs.uv2nix.lib.workspace.loadWorkspace { workspaceRoot = root; };

      overlay = workspace.mkPyprojectOverlay { sourcePreference = "wheel"; };

      # legacy sdists that don't declare their build system
      extraOverrides = final: prev: {
        pyaes = prev.pyaes.overrideAttrs (old: {
          nativeBuildInputs =
            (old.nativeBuildInputs or [ ]) ++ (final.resolveBuildSystem { setuptools = [ ]; });
        });
        tgcrypto = prev.tgcrypto.overrideAttrs (old: {
          nativeBuildInputs =
            (old.nativeBuildInputs or [ ]) ++ (final.resolveBuildSystem { setuptools = [ ]; });
        });
      };

      pythonSet =
        (pkgs.callPackage inputs.pyproject-nix.build.packages { python = pkgs.python312; }).overrideScope
          (
            lib.composeManyExtensions [
              inputs.pyproject-build-systems.overlays.wheel
              overlay
              extraOverrides
            ]
          );

      venv = pythonSet.mkVirtualEnv "mltb-env" workspace.deps.default;

      # runtime source tree: top-level allowlist, no junk
      runtimeTopLevel = [
        "bot"
        "web"
        "myjd"
        "sabnzbdapi"
        "sabnzbd"
        "qBittorrent"
        "aria-nox-nzb.sh"
        "config_sample.py"
        "driveid.py"
        "gen_sa_accounts.py"
        "add_to_team_drive.py"
        "generate_drive_token.py"
        "generate_string_session.py"
        "pyproject.toml"
        "uv.lock"
      ];

      src = lib.cleanSourceWith {
        src = root;
        filter =
          path: type:
          let
            rel = lib.removePrefix (toString root + "/") (toString path);
            top = builtins.head (builtins.split "/" rel);
          in
          rel == ""
          || (
            builtins.elem top runtimeTopLevel
            && !lib.hasSuffix "__pycache__" (toString path)
            && !lib.hasSuffix ".pyc" (toString path)
          );
      };
    in
    {
      packages.mltb = pkgs.stdenv.mkDerivation {
        pname = "mltb";
        version = "0.1.0";

        nativeBuildInputs = [ pkgs.makeBinaryWrapper ];

        buildCommand = ''
          mkdir -p $out/share/mltb $out/bin

          cp -r --no-preserve=mode ${src}/. $out/share/mltb/
          chmod +x $out/share/mltb/aria-nox-nzb.sh

          # python env bins on PATH: gunicorn, par2, yt-dlp, ...
          for bin in ${venv}/bin/*; do
            ln -s "$bin" "$out/bin/$(basename "$bin")"
          done

          # python-magic ctypes-loads libmagic from LD_LIBRARY_PATH
          makeBinaryWrapper ${venv}/bin/python $out/bin/mltb \
            --set PYTHONPATH "$out/share/mltb" \
            --prefix LD_LIBRARY_PATH : ${lib.makeLibraryPath [ pkgs.file ]} \
            --add-flags "-m bot"

          # catches missing deps at build time instead of at deploy:
          # imports the full bot module tree (the same chain __main__ loads),
          # with the same LD_LIBRARY_PATH the mltb wrapper sets
          export LD_LIBRARY_PATH=${lib.makeLibraryPath [ pkgs.file ]}
          export SSL_CERT_FILE=${pkgs.cacert}/etc/ssl/certs/ca-bundle.crt
          PYTHONPATH=$out/share/mltb ${venv}/bin/python -c "import bot.modules"
        '';

        meta.mainProgram = "mltb";
      };

      packages.default = config.packages.mltb;
    };
}
