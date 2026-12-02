# NixOS module: services.mltb - mirror-leech-telegram-bot as a systemd service.
#
# Runtime contract inherited from the docker deployment (kept on purpose to
# avoid diverging from upstream):
#   - runs as root by default: startup.py does `cp .netrc /root/.netrc` in an
#     && chain before starting the aria2/qbittorrent/sabnzbd daemons
#   - DOWNLOAD_DIR is hardcoded to /app/downloads (bot/__init__.py), so /app
#     is a tmpfiles symlink into dataDir
#   - config.py and rclone.conf are copied into dataDir on every start;
#     runtime edits made via bot commands persist in the database only
{
  self,
  lib,
  ...
}:
{
  flake.nixosModules.mltb =
    {
      config,
      lib,
      pkgs,
      ...
    }:
    let
      cfg = config.services.mltb;
      # the daemon script calls `sabnzbdplus`, nixpkgs ships `sabnzbd`
      sabnzbdCompat = pkgs.runCommand "sabnzbdplus-compat" { } ''
        mkdir -p $out/bin
        ln -s ${lib.getExe pkgs.sabnzbd} $out/bin/sabnzbdplus
      '';
    in
    {
      options.services.mltb = {
        enable = lib.mkEnableOption "mirror-leech-telegram-bot" // {
          description = ''
            Mirror/Leech Telegram bot as a systemd service.
            Note: enabling pulls in sabnzbd which requires allowing the unfree
            `unrar` package (nixpkgs.config.allowUnfree or an unfree predicate).
          '';
        };

        package = lib.mkOption {
          type = lib.types.package;
          default = self.packages.${pkgs.stdenv.hostPlatform.system}.mltb;
          description = "The mltb package (python env + bot source + wrapper).";
        };

        dataDir = lib.mkOption {
          type = lib.types.str;
          default = "/var/lib/mltb";
          description = "Mutable state: config.py, rclone.conf, downloads, daemon profiles.";
        };

        user = lib.mkOption {
          type = lib.types.str;
          default = "root";
          description = ''
            Service user. Root matches the docker deployment and is required
            for the /root/.netrc copy in the daemon startup chain; a non-root
            user silently breaks aria2/qbittorrent/sabnzbd downloads.
          '';
        };

        group = lib.mkOption {
          type = lib.types.str;
          default = "root";
        };

        configFile = lib.mkOption {
          type = lib.types.path;
          description = ''
            Path to a config.py (e.g. a sops-rendered secret). Installed to
            dataDir/config.py on every service start.
          '';
        };

        rcloneConfigFile = lib.mkOption {
          type = lib.types.nullOr lib.types.path;
          default = null;
          description = "Optional rclone.conf, installed to dataDir/rclone.conf on every start.";
        };

        environment = lib.mkOption {
          type = lib.types.attrsOf lib.types.str;
          default = { };
          description = "Extra environment variables for the service.";
        };
      };

      config = lib.mkIf cfg.enable {
        # DOWNLOAD_DIR = /app/downloads/ is hardcoded in bot/__init__.py
        systemd.tmpfiles.rules = [ "L+ /app - - - - ${cfg.dataDir}" ];

        systemd.services.mltb = {
          description = "mirror-leech-telegram-bot";
          wantedBy = [ "multi-user.target" ];
          after = [ "network-online.target" ];
          wants = [ "network-online.target" ];

          preStart = ''
            mkdir -p ${cfg.dataDir}
            # seed bot-mutable config dirs from the package, never overwrite
            cp -rn --no-preserve=mode ${cfg.package}/share/mltb/sabnzbd ${cfg.dataDir}/ 2>/dev/null || true
            cp -rn --no-preserve=mode ${cfg.package}/share/mltb/qBittorrent ${cfg.dataDir}/ 2>/dev/null || true
            # startup.py chmods +x this, so it must live in dataDir
            install -m 755 ${cfg.package}/share/mltb/aria-nox-nzb.sh ${cfg.dataDir}/aria-nox-nzb.sh
            touch ${cfg.dataDir}/.netrc
            chmod 600 ${cfg.dataDir}/.netrc
            install -m 600 ${cfg.configFile} ${cfg.dataDir}/config.py
            ${lib.optionalString (cfg.rcloneConfigFile != null) ''
              install -m 600 ${cfg.rcloneConfigFile} ${cfg.dataDir}/rclone.conf
            ''}
          '';

          serviceConfig = {
            User = cfg.user;
            Group = cfg.group;
            WorkingDirectory = cfg.dataDir;
            StateDirectory = lib.optionalString (lib.hasPrefix "/var/lib/" cfg.dataDir) (
              lib.removePrefix "/var/lib/" cfg.dataDir
            );
            ExecStart = lib.getExe cfg.package;
            # daemons (aria2c/qbittorrent-nox/sabnzbd) stay in the cgroup;
            # default control-group kill mode reaps them on stop/restart
            Restart = "on-failure";
            RestartSec = 15;
          };

          environment = {
            PYTHONUNBUFFERED = "1";
          }
          // cfg.environment;

          path = [
            cfg.package # python env bins: gunicorn, par2, yt-dlp, ...
            sabnzbdCompat
            pkgs.aria2
            pkgs.qbittorrent-nox
            pkgs.rclone
            pkgs.ffmpeg
            pkgs.p7zip
            pkgs.sabnzbd
            pkgs.curl
            pkgs.gawk
          ];
        };
      };
    };

  flake.nixosModules.default = self.nixosModules.mltb;
}
