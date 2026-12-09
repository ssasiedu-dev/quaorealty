# -*- coding: utf-8 -*-
"""Tickets now remember whether they blocked their room. Open tickets that
blocked a room before this version get the flag, so closing them still
releases the room."""


def migrate(cr, version):
    cr.execute("""
        UPDATE maintenance_request mr
           SET next_room_blocked = TRUE,
               next_room_prev_status = 'green_ready'
          FROM next_room r
         WHERE r.id = mr.next_room_id
           AND mr.auto_block_room
           AND COALESCE(mr.archive, FALSE) = FALSE
           AND mr.next_state != 'verified'
           AND r.status = 'grey_blocked'
           AND COALESCE(r.blocked_reason, '') LIKE 'Maintenance%%'
    """)
