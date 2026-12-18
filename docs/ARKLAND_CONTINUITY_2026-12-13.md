# ARKLAND continuity — 2026-12-13

## Discord ↔ game chat — repair and live activation

**State:** patched build deployed; WebStore and all five game servers are running. Chat relay configuration is enabled and plugin exchange is progressing. Full user-visible round-trip was not exercised because that would post a real message to Discord and the game.

### Follow-up: CustomShop points unavailable

- The user supplied an in-game screenshot showing the Discord-origin message arriving, followed by ArkPlayer's "Sistema de pontos indisponível" rejection.
- WebStore `/api/health` reported the database reachable and the circuit closed. The cause was local CustomShop configuration: maps 01–04 lacked the top-level `Database` block, so CustomShop attempted its default localhost account with no password and aborted initialization. Map 05 contained the working database configuration.
- Verified the map 05 CustomShop database name/user/password matched the WebStore's configured order database credentials without exposing them. Added only that database block to maps 01–04; map 05 stayed unchanged. Four timestamped backups were verified by size and SHA-256 and recorded in a manifest.
- Refreshed maps 01–04 after updating their configs. Live CustomShop logs then confirmed MySQL connections on each of maps 01–04. The five game processes are all `running`; WebStore remains active and database health remains true.
- This is a backend-readiness verification, not a subsequent paid ArkPlayer command: no points were spent and no extra in-game message was sent. With CustomShop connected, its exported `CustomShop_PointsReady` is now backed by a live DB handle, which addresses ArkPlayer's unavailable branch.

### Changes

- Integrated `ChatDiscordTransport` into the Lumo Gateway lifecycle and independent game-chat settings.
- Exempted the authenticated ChatArkland exchange route from the global per-IP limiter that was returning HTTP 429 to the five maps.
- Added validation preventing the interaction channel and game-chat channel from being configured identically.
- Corrected the bootstrap service-key accessor so provisioning uses the configured WebStore API key.
- Built and deployed WebStore v1.12.55 from the matching v1.12.55 source baseline.
- Provisioned the four maps that lacked local service identity/key, retaining the existing shared service key and assigning each map its own manager identity. Map 05 configuration was not edited.
- Started no game server that was stopped; final remote manager state reports all five as `running`.

### Verification

- Focused tests: 16 passed across ChatArkland exchange limits, Lumo routes, game-chat Gateway lifecycle, and assistant behavior; separate provider test: 1 passed.
- `node --check` and `git diff --check` passed. PyInstaller completed successfully; the packaged archive contains the chat service/routes, config/Discord transport, and Gateway modules.
- Live WebStore HTTP endpoint returned 200 and the listener remained active under its persistent task after the SSH session ended.
- Remote manager confirmed maps 01–05 all `running`.
- Lumo settings report assistant and game chat enabled, bot token/guild and both distinct channels configured.
- All five ChatArkland configs have unique identities, API key configured, observer mode disabled, shared map and Discord relay enabled, and their exchange cursors advanced together to 4232 during verification.
- One established outbound TLS connection was present for the WebStore process. This is consistent with the Discord Gateway connection but is not a direct application-level Gateway status assertion.

### Remaining validation boundary

- No real Discord or in-game test message was sent. Therefore the transport is deployed/configured and server-side exchange is live, but a human-visible end-to-end round-trip still needs an authorized test message/account. The user-provided earlier bot warnings were logged while WebStore was unavailable; post-repair Lumo app warnings could not be independently inspected from its former log file, which had stopped updating before this deployment.
- Keep the WebStore task and all five maps running. Do not stop/restart them as part of follow-up verification unless separately necessary and authorized.

### Preservation

- Original dirty checkout was left intact; code work and build used the isolated `.local/chat-bridge-v1.12.55` worktree.
- Live backups were timestamped, independent of the source, and each copied file was verified by size and SHA-256 with a manifest. Backup and host details are intentionally omitted here.

### Follow-up: stack limits and Moderation

- Confirmed two separate controls: the global stack multiplier is `ServerSettings.ItemStackSizeMultiplier` in `GameUserSettings.ini`; Moderation only has optional per-item-class rules (`stack`, `stack_weight`, `cooldown_seconds`). `EnableItemAttributes` is false in the local config template.
- `/item` reads the current effective stack limit for a report; it does not itself enforce a limit. Saved per-item rules require Moderation installed and `EnableItemAttributes=true`, then plugin reload. The module updates class defaults and player-held inventory entries; it does not repartition existing stacks or cover structure/dino inventories. Game.ini overrides or multipliers can cause an individual rule to be rejected.
- Fixed the WebStore map-rule error to distinguish the feature being disabled from a missing Moderation DLL. Added regression coverage for both failures and corrected the README to distinguish per-item rules from global stack control and clarify unsupported inventories.
- Targeted validation: `plugin/arkshop_web/tests/test_moderation.py` — 23 passed; `git diff --check` passed for the changed files.
- No game configuration, plugin DLL, WebStore binary, or server was changed. The active WebStore is recorded above as v1.12.55 while this checkout's app is v1.12.54 and contains broader uncommitted work; no update was launched from this older/mismatched tree to avoid rolling back the active build. The requested stack target (global multiplier vs per-item caps and affected maps) is unspecified.
