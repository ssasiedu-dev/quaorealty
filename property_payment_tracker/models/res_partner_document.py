# -*- coding: utf-8 -*-
from odoo import api, fields, models

# The four property documents every customer file must contain (25% each).
# (key, label). Field names follow the pattern ppt_doc_<key>, ppt_doc_<key>_name,
# ppt_doc_<key>_date and ppt_doc_<key>_user_id.
PPT_DOCUMENTS = [
    ('reservation', 'Reservation Form'),
    ('offer', 'Offer Letter'),
    ('spa', 'Sales & Purchase Agreement (SPA)'),
    ('sublease', 'Sublease'),
]
PPT_DOC_GROUP = 'property_payment_tracker.group_property_user'


class ResPartner(models.Model):
    _inherit = 'res.partner'

    # ---- Reservation Form ---------------------------------------------
    ppt_doc_reservation = fields.Binary(
        string="Reservation Form", attachment=True, copy=False, groups=PPT_DOC_GROUP)
    ppt_doc_reservation_name = fields.Char(
        string="Reservation Form File", copy=False, tracking=True, groups=PPT_DOC_GROUP)
    ppt_doc_reservation_date = fields.Date(
        string="Reservation Form Uploaded On", copy=False, groups=PPT_DOC_GROUP)
    ppt_doc_reservation_user_id = fields.Many2one(
        'res.users', string="Reservation Form Uploaded By", copy=False, groups=PPT_DOC_GROUP)

    # ---- Offer Letter -------------------------------------------------
    ppt_doc_offer = fields.Binary(
        string="Offer Letter", attachment=True, copy=False, groups=PPT_DOC_GROUP)
    ppt_doc_offer_name = fields.Char(
        string="Offer Letter File", copy=False, tracking=True, groups=PPT_DOC_GROUP)
    ppt_doc_offer_date = fields.Date(
        string="Offer Letter Uploaded On", copy=False, groups=PPT_DOC_GROUP)
    ppt_doc_offer_user_id = fields.Many2one(
        'res.users', string="Offer Letter Uploaded By", copy=False, groups=PPT_DOC_GROUP)

    # ---- Sales & Purchase Agreement ----------------------------------
    ppt_doc_spa = fields.Binary(
        string="Sales & Purchase Agreement (SPA)", attachment=True, copy=False, groups=PPT_DOC_GROUP)
    ppt_doc_spa_name = fields.Char(
        string="SPA File", copy=False, tracking=True, groups=PPT_DOC_GROUP)
    ppt_doc_spa_date = fields.Date(
        string="SPA Uploaded On", copy=False, groups=PPT_DOC_GROUP)
    ppt_doc_spa_user_id = fields.Many2one(
        'res.users', string="SPA Uploaded By", copy=False, groups=PPT_DOC_GROUP)

    # ---- Sublease -----------------------------------------------------
    ppt_doc_sublease = fields.Binary(
        string="Sublease", attachment=True, copy=False, groups=PPT_DOC_GROUP)
    ppt_doc_sublease_name = fields.Char(
        string="Sublease File", copy=False, tracking=True, groups=PPT_DOC_GROUP)
    ppt_doc_sublease_date = fields.Date(
        string="Sublease Uploaded On", copy=False, groups=PPT_DOC_GROUP)
    ppt_doc_sublease_user_id = fields.Many2one(
        'res.users', string="Sublease Uploaded By", copy=False, groups=PPT_DOC_GROUP)

    # ---- Completion ---------------------------------------------------
    ppt_doc_count = fields.Integer(
        string="Property Documents", compute='_compute_ppt_doc_progress', store=True,
        groups=PPT_DOC_GROUP, help="How many of the 4 property documents have been uploaded.")
    ppt_doc_progress = fields.Float(
        string="Documents (%)", compute='_compute_ppt_doc_progress', store=True,
        groups=PPT_DOC_GROUP,
        help="Reservation Form, Offer Letter, SPA and Sublease count 25% each.")
    ppt_doc_status = fields.Selection([
        ('none', 'No documents'),
        ('incomplete', 'Incomplete'),
        ('complete', 'Complete'),
    ], string="Documents Status", compute='_compute_ppt_doc_progress', store=True, groups=PPT_DOC_GROUP)
    ppt_doc_missing = fields.Char(
        string="Missing Documents", compute='_compute_ppt_doc_progress', store=True, groups=PPT_DOC_GROUP)

    @api.depends(*['ppt_doc_%s' % key for key, _label in PPT_DOCUMENTS])
    def _compute_ppt_doc_progress(self):
        total = len(PPT_DOCUMENTS)
        for partner in self:
            # bin_size: only check presence, never load the files themselves
            record = partner.with_context(bin_size=True)
            missing = [label for key, label in PPT_DOCUMENTS if not record['ppt_doc_%s' % key]]
            count = total - len(missing)
            partner.ppt_doc_count = count
            partner.ppt_doc_progress = 100.0 * count / total
            partner.ppt_doc_status = 'complete' if count == total else ('incomplete' if count else 'none')
            partner.ppt_doc_missing = ', '.join(missing)

    def write(self, vals):
        doc_keys = [key for key, _label in PPT_DOCUMENTS if 'ppt_doc_%s' % key in vals]
        if doc_keys:
            vals = dict(vals)
            today = fields.Date.context_today(self)
            for key in doc_keys:
                uploaded = bool(vals['ppt_doc_%s' % key])
                vals.setdefault('ppt_doc_%s_date' % key, today if uploaded else False)
                vals.setdefault('ppt_doc_%s_user_id' % key, self.env.uid if uploaded else False)
                if not uploaded:
                    vals.setdefault('ppt_doc_%s_name' % key, False)
        return super().write(vals)

    @api.model_create_multi
    def create(self, vals_list):
        today = fields.Date.context_today(self)
        for vals in vals_list:
            for key, _label in PPT_DOCUMENTS:
                if vals.get('ppt_doc_%s' % key):
                    vals.setdefault('ppt_doc_%s_date' % key, today)
                    vals.setdefault('ppt_doc_%s_user_id' % key, self.env.uid)
        return super().create(vals_list)
