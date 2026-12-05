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
                            'grey_blocked, excluding it from booking availability.')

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
    def _next_block_room(self):
        for rec in self:
            if rec.auto_block_room and rec.next_room_id:
                rec.next_room_id.sudo().action_set_blocked(reason='Maintenance: %s' % rec.name)

    def _next_release_room(self):
        for rec in self:
            room = rec.next_room_id.sudo()
            if rec.auto_block_room and room and room.status == 'grey_blocked':
                other_open = self.sudo().search_count([
                    ('id', '!=', rec.id), ('next_room_id', '=', room.id),
                    ('auto_block_room', '=', True), ('next_state', '!=', 'verified')])
                if not other_open:
                    room.action_clear_block()

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('assigned_officer_id') and vals.get('next_state', 'new') == 'new':
                vals['next_state'] = 'assigned'
        records = super().create(vals_list)
        records._next_block_room()
        # next_sms: 'New ticket logged' trigger fires to assigned_officer_id here.
        return records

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
