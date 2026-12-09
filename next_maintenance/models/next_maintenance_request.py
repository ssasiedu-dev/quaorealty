# -*- coding: utf-8 -*-
from odoo import _, api, fields, models
from odoo.exceptions import UserError


class MaintenanceRequest(models.Model):
    """Extends Odoo's native `maintenance.request` rather than reinventing a
    parallel model, per the "extend native apps wherever functionality
    overlaps" instruction. Adds room/property scoping, a guest/housekeeping/
    front-desk raised_by_type, the specified state machine, and the
    auto-block-room-while-open behaviour."""
    _inherit = 'maintenance.request'

    next_room_id = fields.Many2one('next.room', string='Room',
                                   domain="[('property_id', '=?', next_property_id)]")
    # Was a plain related=next_room_id.property_id - but a preventive ticket
    # against PROPERTY-WIDE equipment (generator, pool pump, lobby AC - see
    # next_maintenance_equipment.py) has no next_room_id at all, so it fell
    # through to no property link whatsoever and was invisible to every
    # property-scoped report/dashboard (the per-property Manager Dashboard
    # this field exists for). Falls back to the equipment's own property
    # when there's no room.
    # Editable (readonly=False) so a property-wide job with no room and no
    # equipment - a broken corridor light, a gate motor - can still be
    # logged against its property and show up in the NEXT menu/reports.
    next_property_id = fields.Many2one(
        'next.property', string='Property', compute='_compute_next_property_id', store=True,
        readonly=False, index=True)

    @api.depends('next_room_id.property_id', 'equipment_id.next_property_id')
    def _compute_next_property_id(self):
        for rec in self:
            rec.next_property_id = (rec.next_room_id.property_id or rec.equipment_id.next_property_id
                                    or rec.next_property_id)

    raised_by_type = fields.Selection([
        ('guest', 'Guest (Portal)'),
        ('owner', 'Property Owner (Portal)'),
        ('housekeeping', 'Housekeeping'),
        ('front_desk', 'Front Desk'),
        ('staff', 'Other Staff'),
    ], default='staff', required=True)

    assigned_officer_id = fields.Many2one(
        'res.users', string='Maintenance Officer',
        domain=lambda self: [('group_ids', 'in', self.env.ref('next_base.group_next_maintenance_officer').id)])

    next_state = fields.Selection([
        ('new', 'New'),
        ('assigned', 'Assigned'),
        ('in_progress', 'In Progress'),
        ('resolved', 'Resolved'),
        ('verified', 'Verified'),
    ], default='new', required=True, tracking=True)

    auto_block_room = fields.Boolean(
        default=True, help='While this request is open, automatically set the room to '
                            'grey_blocked, excluding it from booking availability. An occupied '
                            'room is never blocked: the guest stays, and the room status is left alone.')
    # Whether THIS ticket blocked its room, and the status the room had
    # before, so closing the ticket puts the room back exactly as it was
    # (Ready, or Dirty) instead of always forcing it to Ready.
    next_room_blocked = fields.Boolean(string='Blocked the Room', readonly=True, copy=False)
    next_room_prev_status = fields.Char(readonly=True, copy=False)

    days_open = fields.Integer(
        compute='_compute_days_open', string='Days Open',
        help='Days since the request date; for a closed ticket, days it took to close.')
    is_late = fields.Boolean(
        compute='_compute_days_open', search='_search_is_late', string='Late',
        help='Still open after its scheduled date.')

    service_request_id = fields.Many2one('next.service.request', string='Originating Guest Request',
                                          help='Set when this ticket was escalated from a guest '
                                               'service request raised through the portal.')

    reported_by_owner_id = fields.Many2one(
        'res.partner', string='Reported By Owner', readonly=True, copy=False,
        help='Set when raised_by_type is "owner" - the owner who filed it from their portal, '
             'kept even if the room\'s ownership changes later.')

    actual_cost = fields.Float(
        string='Actual Cost', help='What this ticket actually cost (parts/labour/callout fee). '
                                    'For a preventive ticket, logged to the equipment\'s cost log '
                                    'and rolled into its Total Maintenance Cost when this ticket '
                                    'is verified - leave at 0 if there was no cost or none was tracked.')

    guest_phone = fields.Char(
        compute='_compute_guest_phone', string='Guest Phone',
        help='The reporting guest\'s phone number, so the officer can call back without opening '
             'the service request or the contact record. Blank for tickets not raised by a guest.')

    requires_external_team = fields.Boolean(
        string='Needs External Team', tracking=True,
        help='Ticked when this job is beyond the in-house team and needs an outside '
             'contractor/specialist - e.g. a licensed electrician, a lift technician.')
    external_contractor_name = fields.Char(string='Contractor/Company')
    external_contractor_phone = fields.Char(string='Contractor Phone')
    external_request_notes = fields.Text(
        string='External Team Notes', help='What the external team needs to know or bring, '
                                             'and any quote/scheduling details.')
    external_requested_by_id = fields.Many2one('res.users', string='Requested By', readonly=True, copy=False)
    external_requested_date = fields.Datetime(string='Requested On', readonly=True, copy=False)

    @api.depends('request_date', 'close_date', 'next_state', 'schedule_date')
    def _compute_days_open(self):
        today = fields.Date.context_today(self)
        now = fields.Datetime.now()
        for rec in self:
            start = rec.request_date or (rec.create_date and rec.create_date.date()) or today
            end = rec.close_date if rec.next_state == 'verified' and rec.close_date else today
            rec.days_open = max(0, (end - start).days)
            rec.is_late = bool(rec.next_state != 'verified' and not rec.archive and rec.schedule_date
                               and rec.schedule_date < now)

    def _search_is_late(self, operator, value):
        late = ['&', '&', ('next_state', '!=', 'verified'), ('archive', '=', False),
                ('schedule_date', '<', fields.Datetime.now())]
        positive = (operator in ('=', '==') and value) or (operator in ('!=', '<>') and not value)
        return late if positive else ['!'] + late

    @api.onchange('equipment_id')
    def _onchange_equipment_location(self):
        # A ticket raised against equipment takes its location from it.
        if self.equipment_id.next_room_id and not self.next_room_id:
            self.next_room_id = self.equipment_id.next_room_id
        if self.equipment_id.next_property_id and not self.next_property_id:
            self.next_property_id = self.equipment_id.next_property_id

    @api.depends('service_request_id.partner_phone')
    def _compute_guest_phone(self):
        for rec in self:
            rec.guest_phone = rec.service_request_id.partner_phone

    def action_request_external_team(self):
        """Maintenance staff flag that a ticket is beyond the in-house team -
        logged on the ticket (contractor/notes) and chatter-noted immediately;
        next_sms (if installed) also alerts the maintenance supervisor(s), the
        same pattern as the 'New ticket logged' trigger in trigger_maintenance.py."""
        self.write({
            'requires_external_team': True,
            'external_requested_by_id': self.env.user.id,
            'external_requested_date': fields.Datetime.now(),
        })
        for rec in self:
            rec.message_post(body=(
                'External team requested%s%s' % (
                    ' - %s' % rec.external_contractor_name if rec.external_contractor_name else '',
                    ' (%s)' % rec.external_contractor_phone if rec.external_contractor_phone else '',
                )))
            # next_sms: 'External team requested' trigger fires to maintenance supervisors here.

    # ------------------------------------------------------------------
    # Stage <-> next_state sync
    # ------------------------------------------------------------------
    @api.model
    def _next_get_stage(self, kind):
        """Native maintenance stage matching a NEXT state: 'new' (New
        Request), 'progress' (In Progress) or 'done' (Repaired - a done
        stage). Falls back to searching by the done flag if the native
        stages were renamed or deleted."""
        xmlids = {'new': 'maintenance.stage_0', 'progress': 'maintenance.stage_1',
                  'done': 'maintenance.stage_3'}
        Stage = self.env['maintenance.stage']
        stage = self.env.ref(xmlids[kind], raise_if_not_found=False)
        if stage and bool(stage.done) == (kind == 'done'):
            return stage
        if kind == 'done':
            return Stage.search([('done', '=', True)], order='sequence, id', limit=1)
        open_stages = Stage.search([('done', '=', False)], order='sequence, id')
        if kind == 'progress' and len(open_stages) > 1:
            return open_stages[1]
        return open_stages[:1]

    def _next_state_vals(self, state, stage_kind):
        vals = {'next_state': state}
        stage = self._next_get_stage(stage_kind)
        if stage:
            vals['stage_id'] = stage.id
        return vals

    # Room blocking is a side effect of the ticket, not something the
    # maintenance user edits directly - they only have read access to
    # next.room, which is why creating/closing a room ticket used to fail
    # with an access error for maintenance staff. Done as superuser here.
    FREE_ROOM_STATUSES = ('green_ready', 'red_pending_checkout')

    def _next_other_blockers(self, room):
        return self.sudo().search([
            ('id', 'not in', self.ids), ('next_room_id', '=', room.id), ('next_room_blocked', '=', True),
            ('next_state', '!=', 'verified'), ('archive', '=', False)])

    def _next_block_room(self):
        for rec in self:
            room = rec.next_room_id.sudo()
            if not rec.auto_block_room or not room or rec.next_room_blocked:
                continue
            if room.status in self.FREE_ROOM_STATUSES:
                rec.sudo().write({'next_room_blocked': True, 'next_room_prev_status': room.status})
                room.action_set_blocked(reason='Maintenance: %s' % rec.name)
            elif room.status == 'grey_blocked' and (room.blocked_reason or '').startswith('Maintenance'):
                # Already held by another maintenance ticket: share the hold,
                # keep the status the room had before the first ticket.
                other = rec._next_other_blockers(room)[:1]
                rec.sudo().write({'next_room_blocked': True,
                                  'next_room_prev_status': other.next_room_prev_status or 'green_ready'})
            else:
                # Occupied / expecting a check-in (or held for something else,
                # e.g. an owner viewing): blocking would overwrite that status
                # and closing the ticket would then mark an occupied room Ready.
                label = dict(room._fields['status'].selection).get(room.status, room.status)
                rec.message_post(body=_('Room %(room)s was not blocked: it is %(status)s. '
                                        'It stays bookable as it is.', room=room.name, status=label))

    def _next_release_room(self):
        for rec in self:
            room = rec.next_room_id.sudo()
            if not rec.next_room_blocked:
                continue
            rec.sudo().write({'next_room_blocked': False})
            if room and room.status == 'grey_blocked' and not rec._next_other_blockers(room):
                room.write({'status': rec.next_room_prev_status if rec.next_room_prev_status in self.FREE_ROOM_STATUSES
                            else 'green_ready', 'blocked_reason': False})

    def archive_equipment_request(self):
        # Native "Cancel": a cancelled ticket must give its room back.
        res = super().archive_equipment_request()
        self._next_release_room()
        return res

    def reset_equipment_request(self):
        res = super().reset_equipment_request()
        self.filtered(lambda r: r.next_state == 'verified').write({'next_state': 'new'})
        self._next_block_room()
        return res

    def unlink(self):
        self._next_release_room()
        return super().unlink()

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('assigned_officer_id') and vals.get('next_state', 'new') == 'new':
                vals['next_state'] = 'assigned'
        records = super().create(vals_list)
        records._next_block_room()
        records.filtered(lambda r: not r.assigned_officer_id)._next_alert_supervisors()
        # next_sms: 'New ticket logged' trigger fires to assigned_officer_id here.
        return records

    def _next_alert_supervisors(self):
        """Guest, owner and front-desk tickets arrive with no officer: give
        every maintenance supervisor a to-do so somebody assigns them, instead
        of the ticket sitting in New with nobody told."""
        group = self.env.ref('next_base.group_next_maintenance_supervisor', raise_if_not_found=False)
        if not group:
            return
        # Users given the Supervisor level directly; failing that, anyone who
        # has it through another level (e.g. Hotel Manager).
        supervisors = group.sudo().user_ids.filtered(lambda u: u.active and not u.share) or \
            self.env['res.users'].sudo().search([('all_group_ids', 'in', group.id), ('share', '=', False)])
        for rec in self:
            for user in supervisors[:5]:
                rec.sudo().activity_schedule(
                    'mail.mail_activity_data_todo', user_id=user.id,
                    summary=_('Assign maintenance ticket: %s', rec.name),
                    note=_('Raised by %s%s', dict(rec._fields['raised_by_type'].selection).get(rec.raised_by_type),
                           (' - %s' % rec.next_room_id.display_name) if rec.next_room_id else ''))

    def write(self, vals):
        # Two independent controls can close a ticket: our own next_state
        # statusbar (via action_verify, below), or native Maintenance's own
        # Kanban - dragging a card to a stage with stage_id.done=True, which
        # officers use day-to-day and which never touches next_state at all.
        # The room must auto-release back to available whichever one closes
        # the ticket - not just when action_verify() happens to be called -
        # otherwise staff fall back to fixing the room status by hand, which
        # is exactly the gap this override closes.
        closing_stage_now = reopening_stage_now = False
        if vals.get('stage_id'):
            target_done = bool(self.env['maintenance.stage'].browse(vals['stage_id']).done)
            closing_stage_now = target_done
            reopening_stage_now = not target_done
        becoming_verified = vals.get('next_state') == 'verified' or closing_stage_now
        newly_closed = self.filtered(lambda r: r.next_state != 'verified') if becoming_verified else self.browse()

        # Dragged back out of a done stage (or explicitly reopened): the
        # ticket is open again, so next_state must follow and the room is
        # blocked again.
        reopened = self.browse()
        if not becoming_verified and (reopening_stage_now or vals.get('next_state')):
            reopened = self.filtered(lambda r: r.next_state == 'verified')
            if reopened and 'next_state' not in vals and reopened == self:
                vals = dict(vals, next_state='in_progress')

        if vals.get('assigned_officer_id') and 'next_state' not in vals:
            if all(r.next_state == 'new' for r in self):
                vals = dict(vals, next_state='assigned')

        if newly_closed and 'next_state' not in vals:
            # Fold the next_state sync into this same write (one DB write,
            # no re-entering write() recursively) - harmless no-op for any
            # record in self that doesn't belong to newly_closed, since it
            # would already be 'verified'... but to avoid touching those
            # records' next_state unnecessarily, only merge this in when the
            # whole recordset is becoming verified together.
            if newly_closed == self:
                vals = dict(vals, next_state='verified')

        res = super().write(vals)

        for rec in reopened:
            if rec.next_state == 'verified':
                rec.next_state = 'in_progress'  # mixed recordset fallback
        reopened._next_block_room()

        for rec in newly_closed:
            if rec.next_state != 'verified':
                rec.next_state = 'verified'  # mixed recordset fallback: see above
            rec._next_release_room()
            if rec.service_request_id:
                rec.service_request_id.sudo().action_resolve()
            if rec.equipment_id:
                # Equipment and its cost log are maintained by supervisors;
                # an officer closing the ticket still has to be able to
                # trigger the bookkeeping, hence sudo().
                if rec.maintenance_type == 'preventive':
                    # Rolls the equipment's schedule forward and logs
                    # actual_cost (if the officer filled it in) to its cost
                    # log - see maintenance.equipment.action_log_maintenance_done.
                    rec.equipment_id.sudo().action_log_maintenance_done(
                        cost=rec.actual_cost, description='Preventive ticket %s completed' % rec.name)
                elif rec.actual_cost:
                    self.env['next.equipment.cost.line'].sudo().create({
                        'equipment_id': rec.equipment_id.id,
                        'cost_type': 'repair',
                        'amount': rec.actual_cost,
                        'description': 'Repair ticket %s completed' % rec.name,
                        'maintenance_request_id': rec.id,
                    })
        return res

    def action_assign(self, officer=None):
        for rec in self:
            target = officer or rec.assigned_officer_id
            if not target:
                raise UserError(_("Choose a Maintenance Officer before assigning %s.", rec.name))
            rec.write({'next_state': 'assigned', 'assigned_officer_id': target.id})
        return True

    def action_start_progress(self):
        self.write(self._next_state_vals('in_progress', 'progress'))
        # next_sms: status-update trigger to guest (if guest-reported) + room owner.
        return True

    def action_resolve(self):
        # Resolved = work done, waiting for a supervisor to check it. The
        # ticket deliberately stays in an OPEN native stage: moving it to
        # "Repaired" (a done stage) here used to close and verify it on
        # the spot, so the Verify step - and the room release that goes
        # with it - happened before anyone had checked the work.
        self.write(self._next_state_vals('resolved', 'progress'))
        # next_sms: status-update trigger to guest (if guest-reported) + room owner.
        return True

    def action_verify(self):
        # All the actual work (room release, linked service-request resolve,
        # equipment cost log) lives in write() above so it applies no
        # matter which control closed the ticket.
        self.write(self._next_state_vals('verified', 'done'))
        return True

    def action_reopen(self):
        self.write(self._next_state_vals('in_progress', 'progress'))
        return True

    def _get_stage_id(self, name):
        stage = self.env['maintenance.stage'].search([('name', '=', name)], limit=1)
        return stage.id if stage else False
