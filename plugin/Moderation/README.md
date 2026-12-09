# Moderation

ARK: Survival Evolved ArkApi plugin for moderation notifications and item
reports. It requires ArkServerAPI and a compatible ARKLAND web backend.

The manager installs `Moderation.dll`, `PluginInfo.json`, and the default
configuration. Updates preserve an existing `config.json`; stop the selected
server before replacing its plugin files.

The ItemManager map selector is built from the configured server catalog.
Historical report IDs are matched to a catalog entry by the exact server name;
they do not create extra map choices. "Items on this map" reads the rules from
that map's `ArkApi/Plugins/Moderation/item_attributes.json`. The "Itens deste
mapa" panel lists those saved rules; saving a rule there makes it persistent
across server restarts.

Build the plugin with `build_cl.bat`. Configuration templates are in
`configs/`. Keep deployment-specific keys and server identifiers out of
version control.
