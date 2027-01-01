# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [18.0.7.21] - 2027-01-02

### Changed

- After the upgrade, a device that is shared with control can only be viewed until the categories of its entities have been fetched with the first connection to Home Assistant. Shares of an entity or an entity group are not affected
- A device that is shared with control: its valves (water, gas) can only be viewed as well. Share a valve on its own or in an entity group to allow control

## [18.0.7.20] - 2027-01-02

### Changed

- A shared device also includes the pages of its entities and their messages. This access ends when an entity moves to another device

## [18.0.7.19] - 2027-01-02

### Changed

- A device that is shared with control: alarm panels, and covers that are a garage door, a gate or a door (`device_class`), can only be viewed as well. Curtains, blinds and covers without a device class can still be controlled, and so can valves and sirens

### Fixed

- When the categories of the entities cannot be fetched from Home Assistant or stored, they are fetched again after a minute, not only with the next connection
- A category that changes while all categories are being fetched is kept

## [18.0.7.18] - 2027-01-02

### Added

- The share window lists which entities the users will be able to control and which they can only view

### Changed

- A device that is shared with control: its locks, buttons, updates, and configuration and diagnostic entities can only be viewed. Share a lock, button or setting on its own (or in an entity group) to allow control. This applies to existing device shares as well. The categories come from Home Assistant with the next connection
- Entities with an unknown state can be used again; only an unavailable device disables its controls
- Plus and minus are disabled while there is no current value, for example the target temperature of a climate device that is off. They used to start from 0. A number can still be typed
- Entity group setup: the list is checked again when the selection changes after the review

### Fixed

- Buttons and switches on the entity cards and in the entity form send their command. Before, only sliders, selections and inputs did

## [18.0.7.17] - 2027-01-02

### Changed

- Numbers and target temperatures beyond the limits of the device are not sent any more; a message shows the limits
- Controls are disabled while the device is not available or its state is unknown. Buttons, scenes, texts and dates can still be used before they have a state
- The history view explains why it is empty: recording is turned off and where to turn it on, or nothing matches the filters
- The limit for outdated data (`odoo_ha_addon.ha_stale_after_minutes`) is at least four heartbeat intervals, so a quiet home is not reported as out of date

### Fixed

- Negative numbers and numbers such as 1e3 can be typed for number entities and target temperatures; -18 was sent as 18. Leaving the input with only a minus sign shows the current value again
- Sliders and inputs follow the entity as soon as Home Assistant reports the new value. When it reports another one, they show it 3.5 seconds after the command
- Portal: a state that arrives during a command is kept when the command fails
- When Home Assistant refuses to send state changes, the data is reported as out of date after a while, although the connection still answers
- Entities with the same ID on several instances: an entity card only follows its own instance

## [18.0.7.16] - 2027-01-02

### Fixed

- Fetching the history from Home Assistant no longer misses the first part of the data now and then (it used to look like there was no history)

## [18.0.7.15] - 2027-01-02

### Added

- Guided setup of an entity group, from the dashboard ("Create Entity Group") and the list of entity groups: select users, devices and entities, check the complete list, then confirm. Nothing is preselected. Users without the Home Assistant User role get it if the person who confirms may manage access rights
- Number entities have an input for exact values next to the slider
- Entity cards show when the state was last updated; the portal shows the unit beside the state

### Fixed

- Portal: the plus and minus buttons of number entities work
- Sliders keep the new value for 3.5 seconds after the command, and an earlier change no longer resets a slider that is being moved. Plus and minus add exact steps (0.3, not 0.30000000000000004)
- Target temperature and humidity use the step and the limits of the device, color temperature can be set to every value. An empty temperature is no longer sent as 0

## [18.0.7.14] - 2027-01-02

### Added

- The pages tell how recent the data is, independent of the connection status: "The data may be out of date. Last updated: ..." appears on the dashboard, in the settings, in the instance list and on the portal when no data has arrived for 5 minutes. The system parameter `odoo_ha_addon.ha_stale_after_minutes` changes the limit (at least 2). Other modules can use `data_freshness` and `data_updated_at` of `ha.instance` and `ha.entity`, or `ha.instance.get_data_freshness()`
- The dashboard explains why there is nothing to see: no Home Assistant role, no instance, or no entity group. HA Managers get a "Create Entity Group" button

### Changed

- Home Assistant without Supervisor (container installations): the hardware card and the network interfaces are hidden instead of showing a message. Other errors still show
- The entity count and the entity list of an area include the entities that follow the area of their device

### Fixed

- The first synchronization assigns areas, devices and labels to the entities. They stayed in "Unassigned" until a later synchronization. Devices added later are fetched as well
- A control on an entity card goes to the instance of that entity, not to the instance selected last
- Portal: the state after a control appears without reloading the page
- Times on the dashboard, in the device cards and on the portal use the time zone of the browser; history is requested in UTC, whatever the time zone of the Home Assistant server
- Numbers such as 21.400000000000002 show as 21.4. The stored state is unchanged
- Some texts of the device dashboard could not be translated

## [18.0.7.13] - 2027-01-02

### Changed

- An entity group without authorized users is visible to HA Managers only, in the list as well as its entities, history, live updates and controls. Before, HA Users saw the group in the list but could not open its entities. **After the upgrade, add the users to the groups that are meant for them**
- Archiving an entity group or an instance takes effect everywhere at once. Archived instances no longer appear for HA Users
- Connection settings (API URL, WebSocket URL, configuration URL of devices) and the connection test are for HA Managers. Everybody else sees the name and the status of an instance
- On the portal, a shared device gives access to its entities with the permission of the share, as its page shows them. If several shares cover an entity, the highest permission counts

### Fixed

- Error messages are plain sentences ("Home Assistant did not answer in time. Please try again.") instead of technical texts. The server log has the details
- Administrators who are not HA Managers can open and save the Odoo settings
- A user who lost access to the instance selected last gets another available instance instead of an error

## [18.0.7.12] - 2026-12-29

### Fixed

- Uninstalling the module leaves no system parameter behind when another Odoo process (`workers` above 0, or a second server) restarts or ends the WebSocket service at that moment. The restart is refused with "The module is being uninstalled." If the uninstallation fails, the settings stay and the restart works again

## [18.0.7.11] - 2026-12-28

### Fixed

- Dashboard, WebSocket status: "Last updated" says 連線中 in Traditional Chinese while the service connects. It said "Connecting"

## [18.0.7.10] - 2026-12-28

### Fixed

- With an invalid or revoked access token Odoo no longer logs in to Home Assistant again and again (5 times about every 5 minutes, without end). It now waits after every rejected login: 5 minutes, then 15 minutes, 1, 3 and at most 6 hours. A new API URL or token and "Restart WebSocket" end the wait at once. The scheduled jobs for states and history do not use the REST API with that token either; before, they sent it every minute, once per recorded entity
- With several Odoo processes (`workers` above 0) only one of them connects an instance. Two connections could be open at the same time, which wrote the history twice. When the process ends or crashes, another one takes over
- "Restart WebSocket" also works when another process has the connection. It takes about 1 second instead of more than 10
- After every (re)connect the current states are fetched once, so entities that changed in the meantime do not keep an old state
- Events that still wait to be written are kept when the service is restarted. A change of a name, area or label that is interrupted is fetched again after the reconnect
- Changes of names, areas, labels and devices from Home Assistant, and removals, are written again when PostgreSQL rejects them because something else changes the same record, as state changes already are
- The WebSocket status is no longer shown as connected while the service waits before its next attempt. The instance form and the dashboard say why there is no connection and when the next attempt is
- A changed API URL or token is used within about a second instead of a minute, and the connection of an archived instance is closed
- Large installations: answers of Home Assistant above 1 MiB (all states, all devices) no longer break the connection
- Uninstalling the module no longer hangs when the connection to Home Assistant runs in the same Odoo process (always with `workers = 0`), and no longer fails because the service, in this or another process, still writes events. The connection is ended first, which takes up to about 10 seconds with many waiting events. The module can be installed again without a restart of Odoo
- When several users press "Restart WebSocket" at nearly the same time, all of them see that it succeeded. All but one waited 10 seconds and saw "Restart failed", or got a database error

## [18.0.7.9] - 2026-12-28

### Fixed

- State changes from Home Assistant are no longer lost when several events of one entity arrive at almost the same time. They were written at once, and PostgreSQL rejected all but one ("could not serialize access due to concurrent update"), so Odoo could keep an old state and the history missed entries. Events of one entity are now written one after the other, in the order they arrive; different entities are still written in parallel
- A state change that is rejected because something else changes the same entity (a synchronization, a user) is written again, up to 5 times in total
- Many waiting events of one entity no longer hold up the other entities
- The connection to Home Assistant is started again by itself about 5 minutes after it gave up (5 failed attempts in a row). It stayed off until the service or Odoo was restarted by hand
- Restarting the WebSocket service while the old connection takes long to stop no longer leads to two connections, which wrote every event twice

## [18.0.7.8] - 2026-12-28

### Fixed

- Entity history: the filters "Today", "Yesterday", "Last 7 Days" and "Last 30 Days" start at midnight in the user's time zone. They started at 00:00 UTC, which is 08:00 in Taipei and the evening before in New York. A favorite saved with one of these filters keeps the old start; save it again
- Entity history chart: the time axis shows the user's time instead of UTC, the same as the list view. As everywhere in Odoo's web client, this is the time zone of the browser. Numeric entities are also correct when the PostgreSQL server itself does not run in UTC
- "Sync Entities" (on an instance and on the settings page) reports a failure when Home Assistant sends no entities over WebSocket or the REST API, and leaves "Last Sync" alone; it said "Entities Synced" and updated the time. The scheduled synchronization still only logs a failure
- The validation messages on the settings page and the detailed results of the connection test are translated; they were always English
- "Sync Registry" reports what really happened. It said "Registry Synced" even when Home Assistant refused the labels, areas or devices, and showed the totals stored in Odoo. It now shows the numbers of this synchronization, a warning with the parts that failed when only some were synced, and a failure when nothing was. The reasons are only in the server log
- "Sync Entities" and "Sync History" show a warning when only a part was synced (for example entities over the REST API, which has no areas, labels and devices) and a failure when nothing could be saved. One broken entry no longer stops the rest
- Saving or deleting a label, area, device or entity in Odoo while Home Assistant cannot be reached shows a warning that Home Assistant was not updated; before, this was only in the server log
- "Restart WebSocket" and starting the WebSocket service manually report a failure when an instance was not started because its URL or token is missing. A share is marked as notified about its expiry only if the notification was created
- Areas that a synchronization creates in Odoo while it processes devices or entities are no longer created a second time in Home Assistant
- The titles of the combined history charts and the names of the states (on, off, unavailable, unknown, heat and so on) on the charts, the controllers and the portal pages are translated. The stored values are unchanged; the fields in the backend lists and forms still show the value from Home Assistant
- The title of the list of the entity history is "History" instead of "Hisotry"
- Entity history charts: switching between combined and separate charts, or changing a filter, while the chart libraries load for the first time no longer raises "Canvas is already in use". An outdated drawing or an outdated answer from the server is dropped, and leaving the view while the libraries load leaves no chart behind
- Entity history charts: when a filter cannot be loaded, the charts stay and a notification says so; Enter in the search box tries again, and so does the next update of the data. Until the next successful change of a filter, the combined/separate button and the automatic redraws did not work
- The charts of other Odoo modules no longer show number labels after the entity history charts were open, and the timelines keep the names of the states after another chart was open
- The timelines show the name of the state inside a bar when the bar is wide enough, in the user's language; they never did. A name that does not fit is shortened, and the tooltip still shows it completely
- Combined history charts: types of entities without a chart of their own (for example scenes) showed an empty line chart. In both modes, numeric states now draw a line and text states a timeline; entities without any such state show "No chartable data". The same goes for sensors with text states, which had an empty line chart in both modes
- The durations in the tooltips of the timelines are translated
- "Sync History" shows a warning instead of "History Sync Failed" when every entity had a bad record but the other records were saved. When records could not be saved, but the history was received, it no longer advises to check the connection to Home Assistant
- The warning "Home Assistant Not Updated" is in the user's language also when the change comes from code or an API call without a language

## [18.0.7.7] - 2026-12-27

### Changed

- Traditional Chinese terms are consistent: Label (synced with Home Assistant) is 標籤, Tag (Odoo only) is 標記, Instance is 實例, Device is 裝置 and User is 使用者 everywhere. The menu with entities, devices and areas is now called "Models" (資料模型); its Chinese was 型號, a product model. An upgrade updates these texts in existing databases and leaves texts you edited alone

### Fixed

- Several databases on one server: installing or upgrading in one database no longer loads, and with `-u` / `-i` even upgrades, the other databases of the same database user, which ended in `SerializationFailure` when two databases were handled at the same time. Databases without this module are no longer loaded at all
- As a consequence, a server started with `-i` / `-u` no longer starts the WebSocket services of its other databases at startup. In threaded mode they start only once somebody accesses that database. With `workers` > 0 the scheduled job starts them, but only in the databases listed in `-d` / `db_name` (all databases if it is not set). A restart without `-i` / `-u` starts them all, as before; an (auto)vacuum or ANALYZE running at that moment is not mistaken for an installation
- The permission badge on the portal pages of entities, groups and devices shows a translated label (View / Control, 檢視 / 控制) instead of the stored value `view` / `control`
- A list opened from a tag, an entity or an entity group shows its own title ("Living Room - Tags") in the user's language; the title was hard-coded in English and the web client showed the general title of the list instead
- The notifications after a sync of entities or history, and "No Instance Selected" on the settings page, are translated; they were always English
- The backend no longer writes the source code of its classes to the browser console on every page. The remaining diagnostic output appears only in developer mode

## [18.0.7.6] - 2026-12-27

### Changed

- All source texts are now English and the former Chinese source texts live in `i18n/zh_TW.po`: English users no longer see Chinese on the dashboards, the portal pages, field help, group descriptions and notifications, and Traditional Chinese users keep the same wording
- Portal pages load this module's web translations (`models/ir_http.py`)
- The module has a description on the Apps page, in English and Traditional Chinese

### Fixed

- Traditional Chinese on device cards: terms shared with Odoo core have their own source text now (next / previous track, at home / away, sensor state "normal", fan direction, ...), so the cards show the right Chinese and Odoo's own screens are not affected

## [18.0.7.5] - 2026-12-27

### Fixed

- Traditional Chinese: `i18n/odoo_ha_addon.pot` was out of date, so Odoo dropped most of `i18n/zh_TW.po` and zh_TW users saw English. The template is now a full Odoo export, existing Chinese is unchanged, the missing entries are translated, and the module name and summary are translated too

## [18.0.7.4] - 2026-11-24

### Fixed

- Dashboard: on a Home Assistant without Supervisor (Container / Core installs, e.g. Docker or Kubernetes) the hardware and network cards show a short grey note instead of a red "Unknown command." error followed by a Python traceback (`/odoo_ha_addon/hardware_info` and `/network_info` return `error_type: supervisor_unavailable`)

### Security

- A failed WebSocket request no longer sends the Python traceback (server file paths and code) back to the browser; it is only written to the server log. Home Assistant's error code is kept in the new `ha.ws.request.queue.error_code` field

## [18.0.7.3] - 2026-11-24

### Security

- `ha.device`, `ha.device.tag` and `ha.label` now have record rules: HA Users only see devices holding an entity of their groups, and tags / labels of the instances of their groups; `/odoo_ha_addon/area_dashboard_data` requires the instance to be visible
- Home Assistant states and history are no longer written to the log (they hold camera tokens and coordinates); only the number of records is logged
- An entity group whose members are all archived stays private on the realtime bus (it used to become public to all HA Users)
- Portal shares grant nothing while the HA instance or the shared group is archived (portal pages, control and realtime bus)
- `onchange` on `ha.entity.share`, `ha.entity.history` and the HA fields of `res.config.settings` requires create / write access (portal users could read instance URLs, names and entity names by id)

## [18.0.7.2] - 2026-11-07

### Security

- Portal: a control share on an `update` entity no longer allows `install` / `skip`; firmware and core updates are HA-Manager-only everywhere
- `/odoo_ha_addon/ha_urls` (HA internal / external / Nabu Casa cloud URLs) requires HA Manager; other users get the standard "manager required" error and HA is not queried
- `/odoo_ha_addon/websocket_status` no longer returns the instance API URL or token presence to non-managers (`url_hidden: true`; the dashboard shows a placeholder)
- `action_share` on entities, entity groups and devices requires HA Manager (the share wizard was already manager-only)

### Fixed

- Share wizard: the "exactly one target" constraint now also runs when no target is given; before, a wizard without a target was accepted and `action_share` could overwrite an unrelated existing share of the selected users
- Legacy `/portal/entity/<id>` redirect follows the same access rule as the entity page (direct or group share)
- Tests updated to the Odoo 18 portal (legacy URLs redirect to `/my/ha`, OWL control component, `/my/ha` hub texts) and user-based share wizard; `assertRaises` tuples replaced

## [18.0.7.1] - 2026-11-07

### Security

- Remove the global (group-less) `ha.ws.request.queue` ACL; the internal WebSocket request queue is now `base.group_system` only (migration removes the old row on update)
- Realtime bus notifications are only sent to authorised users (HA managers, members of entity groups containing the entity, public group => all HA Users, users with a non-expired share on the entity / its group / its device); instance notifications are scoped to the instance; instance switch/fallback notifications only go to the triggering user. `notify_*` helpers are now private
- `/odoo_ha_addon/websocket_restart` requires HA Manager, a positive instance id visible through record rules, and can no longer restart every instance; `/odoo_ha_addon/areas` uses record rules and only managers trigger the full HA sync
- `/odoo_ha_addon/call_service`: domain/service whitelist for HA Users (no `homeassistant`, `hassio`, `shell_command`, `script`, `automation`, ...), every `entity_id` must be visible to the caller on the same instance with a matching domain, target selectors (`area_id`, `device_id`, `floor_id`, `label_id`, `target`) and unknown keys are dropped, numbers must be finite
- Glances endpoints only return entities visible to the caller; `hardware_info` / `network_info` require HA Manager; `entity_related` checks entity visibility
- `ha.entity.group` / `ha.entity.group.tag` are read-only for HA Users (managers manage them); rule caches are invalidated when groups change so grants and revocations apply immediately
- Portal control requires the service domain to equal the entity domain and the URL instance to match; target selectors and unknown parameters are stripped
- `ha.entity.share` records are only readable by their own user (managers see all)
- Model methods that start/stop the WebSocket service, run full syncs or call HA services require HA Manager (or system context)
- No runtime `pip install`: `websockets` is declared in `external_dependencies`
- Token prefixes and full `service_data` are no longer logged
- Portal access tokens of shared targets are reset when a share is revoked or expires

## [18.0.6.2] - 2026-01-21

### Added

#### Portal Enhancements

- Add Portal Breadcrumbs navigation for better user orientation
- Add PortalLiveStatus component for real-time sidebar state display
- Add Entity Control panel to Entity Form View

#### Entity Form View

- Add responsive layout support for better mobile experience
- Fix attributes parsing in Entity Form View

### Fixed

#### Portal

- Prevent portal entity grid overflow with unified card minimum width (150px)
- Add group share fallback for entity access check (fix permission issues when accessing via group share)
- Correct attributes path in portal entity control response handler

### Changed

#### UI Refactoring

- Simplify entity controller UI to match portal style
- Simplify portal entity controller UI structure
- Remove unused LiveStatusCard sub-template from PortalEntityInfo
- Simplify group header UI by removing redundant elements

### Documentation

- Add user guide for sharing feature with screenshots

## [18.0.6.1] - 2026-01-18

### Changed

#### Sharing Mechanism Migration (Token-Based to User-Based)

- Replaced token-based portal access with user-based authentication (`auth='user'`)
- Portal routes now require Odoo login, unauthenticated users are redirected to login page
- Added `/my/ha` page for users to view all entities and groups shared with them
- Instance-based navigation: `/my/ha/<instance_id>` shows entities/groups per HA instance

### Added

#### ha.entity.share Model

- New model `ha.entity.share` for tracking share relationships between entities/groups and users
- SQL constraints for entity/group mutual exclusivity and unique user combinations
- Computed fields: `ha_instance_id`, `is_expired`, `display_name`
- Search support for `is_expired` field with proper domain filtering
- Helper methods: `get_shares_for_user()`, `get_shared_entities_for_user()`, `get_shared_groups_for_user()`

#### Share Wizard (ha.entity.share.wizard)

- New wizard for multi-user sharing with batch create/update support
- Context-aware default population (from entity/group form views)
- Permission level selection: View Only or Can Control
- Optional expiry date setting
- Duplicate handling: updates existing shares instead of creating duplicates
- Display of existing shares count and user list

#### Permission-Based Access Control

- Two permission levels: `view` (read-only) and `control` (can operate devices)
- View permission shows entity state but hides control UI
- Control permission enables device operation via `/portal/call-service` endpoint
- Domain and service whitelist validation for control actions

#### Expiry Management

- Optional expiry date for shares
- Cron job: `_cron_check_expiring_shares()` - notifies share creators 7 days before expiry
- Cron job: `_cron_cleanup_expired_shares()` - removes shares expired for 30+ days
- Expired shares are automatically excluded from access checks

#### Portal /my/ha Integration

- `/my/ha` route displays all HA instances with shares for current user
- `/my/ha/<instance_id>` route shows entities/groups in tabs
- Entity count and group count per instance
- Permission badge display (View/Control)
- Empty state message when no shares exist

#### UI Enhancements

- Slider progress indicator styling for brightness, fan speed, and cover position controls

### Fixed

#### Share Wizard UI

- Remove group wrapper from share wizard alert to fix UI layout issue

#### Permission System

- Clear ir.rule cache when entity group `user_ids` changes to ensure immediate permission updates
- Use `registry.clear_cache()` instead of deprecated `model.clear_caches()` for Odoo 18 compatibility

#### Portal

- Prevent portal entity controller overflow in two-column layout
- Add zh_TW translations for portal templates
- Align portal HA card with standard Odoo portal category structure

#### Cron Jobs

- Remove deprecated `numbercall` field from cron.xml for Odoo 18 compatibility

### Removed

#### Portal Token Mechanism (Deprecated)

- Remove `portal.mixin` inheritance from `ha.entity` and `ha.entity.group` models
- Remove `action_share_portal` method and "Share via Link" buttons from views
- Delete obsolete `test_portal_mixin.py` test file
- Token-based access completely replaced by user-based authentication

### Security

- All portal routes use `auth='user'` requiring Odoo login
- Access controlled via `ha.entity.share` records (no URL manipulation bypass)
- Field whitelists (`PORTAL_ENTITY_FIELDS`, `PORTAL_GROUP_FIELDS`) prevent sensitive data exposure
- `sudo()` used only for read operations, never for write
- Service whitelist (`PORTAL_CONTROL_SERVICES`) restricts allowed control actions
- Expired shares denied access automatically
- Added security tests for ir.rule permission changes

## [18.0.6.0] - 2025-01-10

### Added

#### Portal Sharing (Token-Based Access)

- Portal mixin support for `ha.entity` and `ha.entity.group` models
- Share button in entity and group form views with token generation
- Portal controller with HMAC-based token validation (timing attack prevention)
- Portal QWeb templates for entity and group sharing pages
- Polling optimization with visibility control and visual feedback
- Portal entity control for switch/light/fan/cover/climate/automation/scene/script domains
- Unified portal call-service API via JSON-RPC (`/portal/entity/<id>/call-service`)
- PortalEntityInfo and PortalGroupInfo OWL components
- Portal group entities displayed as responsive card grid layout
- Header-based token authentication (`X-Portal-Token`)

#### Portal UI Redesign (IoT-Style Interface)

- CSS Custom Properties theme system with light/dark mode support
- IoT Toggle Switch styles for binary controls
- Value Slider styles for brightness/speed/position controls
- Sensor Display styles for value and binary sensors
- State change animations with reduced motion support (accessibility)
- Responsive breakpoints and touch target optimization
- WCAG AA compliant color contrast (5.48:1 for green buttons)

#### History Sync Performance

- Parallel history sync with configurable max workers
- Stale subscription cleanup mechanism
- Batch subscription validity check (single DB query optimization)

#### Instance Data Management

- Extended instance data clearing to include devices, labels, and entity tags
- Sync Registry button to sync Labels, Areas, and Devices in order

#### Testing

- Playwright E2E tests for entity controller components
- E2E test configuration (`tests/e2e_tests/e2e_config.yaml`)

### Changed

#### Portal Architecture

- Unified portal token handling and access verification
- Migrated fetchState to JSON-RPC (removed deprecated HTTP endpoint)
- Renamed `entity_id` to `record_id` for clarity in call-service endpoint
- Removed deprecated `portal_entity_control` endpoint

#### Entity Controller Refactoring

- Extracted shared entity control logic into reusable hooks (`useEntityControl`)
- Unified action building with `buildActionsFromConfig` helper
- Unified entity controller action naming conventions
- Declarative `owl-component` tag for portal entity controller

#### UI/UX

- Disabled auto dark mode, use light theme as default
- Translated portal templates to zh_TW

### Fixed

- Prevent HA data deletion during addon uninstall
- CSS `max()` with `env()` escaped for SASS compiler compatibility
- JSON-RPC response wrapper handling in portal service
- Odoo record ID usage for portal API calls (was using HA entity_id)
- KeyError in subscription cleanup during concurrent access
- Timeout handling for parallel history sync tasks

### Documentation

- Added portal sharing feature documentation to CLAUDE.md
- Updated E2E testing section to use Playwright MCP
- Added portal UI testing guide with sample test links
- Formatted share_entities PRD markdown tables
- Clarified clear instance data only affects Odoo, not HA

## [18.0.5.0] - 2025-12-03

### Added

#### Glances Dashboard Integration

- Backend APIs for Glances device discovery and entity retrieval
  - `/glances_devices`: fetch devices via config/device_registry/list
  - `/glances_device_entities`: fetch device entities with states
- GlancesBlock component to display device cards in HA Info page
- GlancesDeviceDashboard action for detailed entity view
  - Group entities by type (CPU, memory, disk, network, etc.)
  - Color-coded status indicators based on values
- ha_data_service extended with `getGlancesDevices`/`getGlancesDeviceEntities` methods

#### Real-time Updates

- Event-driven cache invalidation for Glances dashboard
- Subscribe to `device_registry_updated` WebSocket event from Home Assistant
- Automatically clear Glances cache when devices are added or removed

### Changed

#### Code Quality

- Extract timer intervals to `constants.js` for better maintainability
- Centralize magic numbers (30000ms, 300000ms, etc.) into a single constants file

#### Cleanup

- Remove dead code: unused notification methods (`_notify_entity_update`, `_notify_ha_websocket_status`, `notify_entity_update`)

### Documentation

- Update docs to reflect actual implementation
- Fix TransientModel → Model with bus.listener.mixin in documentation
- Replace `notify_entity_update` with `notify_entity_state_change` in examples
- Update method list and code examples across 5 doc files

## [18.0.4.2] - 2025-11-27

### Added

#### Multi-Instance Support

- POS-style Settings page for HA Instance configuration
- Group-based permission system with explicit authorization
- Instance data clearing wizard with i18n support
- Instance sync timestamps tracking
- Show `ha_instance_id` field in entity list view
- Modal form for creating new HA Instance directly from dashboard

#### Internationalization

- Complete i18n support with Traditional Chinese translations
- Multi-language support throughout the addon

#### Installation & Dependencies

- Auto-install for Python dependencies in `pre_init_hook`
- Support for `--break-system-packages` flag for Debian/Ubuntu pip install
- Lazy import for websockets to enable auto-installation

### Fixed

#### Accessibility

- Standardize ARIA alert roles for accessibility compliance

#### Permissions & Security

- Use correct Odoo API for permission check
- Add error handling and permission check for create instance modal
- Auto-grant HA Manager permission to admin on install
- Prevent API token exposure in debug logs

#### Installation

- Remove `external_dependencies` to allow `pre_init_hook` auto-install

#### Data Integrity

- Add `copy=False` to fields that should not be duplicated
- Remove incorrect `@api.depends` from `entity_count` and `area_count`
- Correct mock patch path for `get_websocket_client` in tests

#### UI/UX

- Make required fields conditional to allow New Instance button
- Remove custom footer from modal form to use default save behavior
- Resolve view validation warnings for fa icons and alerts
- Add simplified modal form for creating new HA instance

### Changed

#### Architecture

- Remove `is_default` field and implement permission-based instance selection
- Replace systray switcher with instance dashboard entry page
- Extract `HACurrentInstanceFilterMixin` to reduce code duplication
- Consolidate menu definitions into `dashboard_menu.xml`
- Simplify HA instance field mapping using related fields

#### Performance

- Restore `cr.commit()` in `get_areas` for better concurrency
- Defer fingerprint update to save action instead of test connection

#### Code Quality

- Improve transaction management and internationalization
- Move loggers to module level
- Improve global settings visual separation

### Documentation

- Reorganize documentation structure
- Refactor CLAUDE.md and split into modular documentation
- Add comments explaining `sudo()` usage for security audit
- Update documentation to reflect `is_default` field removal
- Update architecture diagram to reflect actual implementation
- Update documentation for auto-install hooks and troubleshooting

### Tests

- Add unit tests for `get_areas` and area sync functionality

## [18.0.2.2] - 2025-10-28

### Fixed

- Layout component dependency removed from HA Info dashboard for improved ir.actions.client compatibility
- ACE editor JSON mode configuration removed from entity attributes view

## [18.0.2.1] - 2025-10-28

### Added

#### Entity Controllers

- Cover entity controller with real-time attribute sync (position, tilt)
- Fan entity controller with real-time attribute sync (speed, direction)
- Automation entity controller support
- Scene entity controller support
- Script entity controller support

#### Dashboard Features

- Network information dashboard with fullWidth layout support
- Home Assistant shared URLs display in network dashboard

### Fixed

- Event bubbling in entity controller buttons to prevent unwanted form view navigation
- Dashboard scrolling behavior with proper Odoo Layout integration
- PostgreSQL serialization conflicts in area dashboard with retry mechanism and savepoint isolation

### Performance

- Optimized dashboard initial loading with parallel data fetching

### Refactored

- Standardized all HTTP endpoint response formats with unified wrapper (`_standardize_response()`)
- All endpoints now return consistent `{success: bool, data: dict, error: str}` format

### Documentation

- API response format standardization documentation

## [18.0.2.0] - 2025-10-22

### Added

#### WebSocket Integration

- WebSocket real-time connection support with Home Assistant
- Cross-process WebSocket request queue system (`ws.request.queue` model)
- WebSocket status monitoring and real-time notifications
- Configurable WebSocket heartbeat interval with settings UI
- Intelligent retry mechanism and restart cooldown protection
- Multi-database support for WebSocket service
- WebSocket hardware info and control UI

#### History Data Management

- WebSocket subscription mechanism for history data streaming
- Comprehensive history API endpoints
- Search UI support with filters and grouping for history view
- Entity name and entity_id display fields in history list view
- Chart data structure enhancement with entity_name and entity_id_string fields

#### Real-time Notifications

- Centralized bus bridge pattern implementation (`HaBusBridge`)
- Unified real-time notification system via Odoo bus
- Real-time state change notifications with old/new state tracking
- Real-time WebSocket status updates to frontend

#### Entity Management

- Entity group tagging system with many2many relationships
- Color field support for entity groups with many2many_tags widget
- Sequence field for custom entity group tag ordering
- Friendly name field for HA entities
- Area-based dashboard with Home Assistant area management

#### Device Control

- Unified `EntityController` component with domain-specific controls
- Device control API implementation
- Complete control flow for Home Assistant devices

#### UI/UX Improvements

- Modernized settings UI with dedicated WOOW HA section
- Dashboard action renamed to `ha_info_dashboard` for clarity
- JSON to string conversion for ACE editor display

### Changed

- Renamed `state` field to `entity_state` to avoid Odoo reserved field conflict
- Renamed WebSocket request queue model with `ha` prefix for consistency (`ws.request.queue` → `ha.ws.request.queue`)
- Updated `view_mode` from `tree` to `list` for Odoo 18 compatibility
- Extracted `WebSocketClient` and unified API call logic
- Made WebSocket heartbeat interval dynamically configurable
- Updated menu configuration for better organization

### Fixed

- Error handling for unavailable `ha_data` service in entity demo
- Retry mechanism for database serialization failures
- Timezone handling in WebSocket API calls
- Preservation of HA settings after container restart

### Removed

- Test code and unused sensor model
- queue_job dependency

### Documentation

- Comprehensive WebSocket API documentation for history endpoints
- Bus mechanisms comparison guide (useBus vs bus_service.subscribe)
- Research on Home Assistant history record deduplication strategy
- Documentation structure reorganization
- WebSocket subscription implementation documentation (v1.2)
- Last_changed vs last_updated field explanation

### Infrastructure

- Nginx reverse proxy configuration for Odoo with WebSocket support
- Enhanced uninstall hook with comprehensive data cleanup

## [18.0.1.1] - Previous Release

Initial release with basic Home Assistant integration.

### Added

- Basic entity synchronization from Home Assistant
- Dashboard view for entity display
- REST API integration with Home Assistant
- Configuration management for HA connection settings
