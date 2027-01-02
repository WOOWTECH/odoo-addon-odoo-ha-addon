from datetime import datetime, timezone
import pytz

def parse_iso_datetime(iso_str):
    """A time as Home Assistant sends it, as UTC without time zone and microseconds (as Odoo stores it)"""
    value = datetime.fromisoformat(iso_str.replace('Z', '+00:00'))
    if value.tzinfo:
        value = value.astimezone(timezone.utc)
    return value.replace(tzinfo=None, microsecond=0)

def utc_isoformat(value):
    """A datetime of Odoo (UTC without time zone) for the browser, which needs the time zone"""
    return value.isoformat() + '+00:00' if value else None

def parse_domain_from_entitiy_id(entity_id):
    """
    input:
        entity_id: sensor.weather_temperature
    output:
        'sensor'
    """
    parts = entity_id.split('.')
    if len(parts) != 2:
        raise ValueError(f"Invalid domain format for entity ID {entity_id}")
    return parts[0]

def to_iso_datetime_time_string(dt):
    # 設定時區為 +8 時區
    tz = pytz.timezone('Asia/Taipei')
    dt = dt.astimezone(tz)

    # 格式化為指定格式的字串
    formatted_date = dt.strftime('%Y-%m-%dT%H:%M:%S%z')

    # 在 %z 格式中，時區偏移量是以 "+0800" 的形式顯示的
    # 如果你需要 "+08:00" 的形式，可以手動調整
    formatted_date = formatted_date[:-2] + ':' + formatted_date[-2:]

    # print(formatted_date)
    return formatted_date

def ensure_ha_manager(env):
    """
    Raise AccessError unless the environment is superuser (system code,
    cron, WebSocket worker, explicit sudo()) or the user is an HA Manager.

    Used on public model methods that trigger Home Assistant calls or full
    synchronisations and are therefore reachable through /web/dataset/call_kw.
    """
    if env.su or env.user.has_group('odoo_ha_addon.group_ha_manager'):
        return
    from odoo import _
    from odoo.exceptions import AccessError
    raise AccessError(_('Only Home Assistant Managers can perform this operation.'))


def notify_ha_not_updated(env, names):
    """
    Tell the current user that a change saved in Odoo did not reach Home Assistant.

    The Odoo record is kept on purpose (HA may just be offline), so without
    this warning the saved form looks like a complete success, although the
    next synchronisation may undo the change. The reason is only logged.
    The texts are in the user's language, also when the context has none.
    """
    if not names:
        return
    if not env.context.get('lang'):
        env = env(context={**env.context, 'lang': env.user.lang})
    env.user.partner_id._bus_send('simple_notification', {
        'type': 'warning',
        'title': env._('Home Assistant Not Updated'),
        'message': env._("The change was saved in Odoo, but Home Assistant could not be updated: %s. "
                         "The next synchronization may undo it. The server log has the details.",
                         ', '.join(names)),
        'sticky': True,
    })


def ensure_ha_entity_control(records):
    """
    Raise AccessError unless the current user may control ``records`` the
    same way /odoo_ha_addon/call_service allows it:

    - superuser and HA Managers: always;
    - HA Users: only for entities they can read through the ORM (ir.rule)
      and whose domain is not in MANAGER_ONLY_DOMAINS (script, automation,
      update, ...).
    """
    env = records.env
    if env.su or env.user.has_group('odoo_ha_addon.group_ha_manager'):
        return
    from odoo import _
    from odoo.exceptions import AccessError
    from .service_policy import CONTROL_SERVICES, MANAGER_ONLY_DOMAINS
    if not env.user.has_group('odoo_ha_addon.group_ha_user'):
        raise AccessError(_('Only Home Assistant Users can control entities.'))
    records.check_access('read')
    for record in records:
        if record.domain in MANAGER_ONLY_DOMAINS or record.domain not in CONTROL_SERVICES:
            raise AccessError(_('Only Home Assistant Managers can perform this operation.'))
