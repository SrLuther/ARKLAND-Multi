# Moderation

ARK: Survival Evolved ArkApi plugin for moderation notifications and item
reports. It requires ArkServerAPI and a compatible ARKLAND web backend.

The manager installs `Moderation.dll`, `PluginInfo.json`, and the default
configuration. Updates preserve an existing `config.json`; stop the selected
server before replacing its plugin files.

Build the plugin with `build_cl.bat`. Configuration templates are in
`configs/`. Keep deployment-specific keys and server identifiers out of
version control.
