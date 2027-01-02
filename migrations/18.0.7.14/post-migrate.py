# -*- coding: utf-8 -*-
"""
18.0.7.14: the entity count of an area includes the entities that follow the
area of their device.  The stored numbers only change with the next change of
an entity, so count once.
"""


def migrate(cr, version):
    if not version:
        return
    cr.execute("""
        UPDATE ha_area a SET entity_count = c.total
          FROM (SELECT area.id, count(entity.id) AS total
                  FROM ha_area area LEFT JOIN ha_entity entity ON entity.display_area_id = area.id
                 GROUP BY area.id) c
         WHERE c.id = a.id AND a.entity_count IS DISTINCT FROM c.total
    """)
