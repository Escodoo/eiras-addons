# Copyright 2026 - TODAY, Escodoo
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).

from markupsafe import Markup

from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError, ValidationError


class MaintenanceRequest(models.Model):
    _inherit = "maintenance.request"

    fleet_preventive_id = fields.Many2one(
        "fleet.vehicle.preventive",
        string="Fleet Preventive Tracking",
        ondelete="restrict",
        readonly=True,
        copy=False,
        index=True,
    )
    fleet_preventive_vehicle_id = fields.Many2one(
        related="fleet_preventive_id.vehicle_id", string="Fleet Vehicle"
    )
    fleet_preventive_plan_id = fields.Many2one(
        "fleet.preventive.plan",
        string="Preventive Maintenance Plan",
        ondelete="restrict",
        readonly=True,
        copy=False,
    )
    fleet_preventive_target = fields.Float(
        string="Service Milestone", readonly=True, copy=False
    )
    fleet_preventive_unit = fields.Selection(
        related="fleet_preventive_plan_id.unit", string="Unit"
    )
    fleet_preventive_revision = fields.Integer(
        string="Schedule Revision", default=0, readonly=True, copy=False
    )

    _sql_constraints = [
        (
            "unique_fleet_preventive_milestone",
            "UNIQUE(fleet_preventive_id, fleet_preventive_plan_id, "
            "fleet_preventive_target, fleet_preventive_revision)",
            "A maintenance request already exists for this vehicle, plan and "
            "milestone.",
        )
    ]

    def _filtered_completed_preventive(self):
        """Fleet preventive requests whose service counts as done."""
        scrap_stage = self.env.ref("maintenance.stage_4", raise_if_not_found=False)
        return self.filtered(
            lambda request: request.fleet_preventive_id
            and not request.archive
            and request.stage_id.done
            and request.stage_id != scrap_stage
        )

    def _filtered_pending_preventive(self):
        """Fleet preventive requests still waiting to be done."""
        return self.filtered(
            lambda request: request.fleet_preventive_id
            and not request.archive
            and not request.stage_id.done
        )

    def _check_single_pending_preventive(self):
        """A vehicle has at most one pending preventive request."""
        for tracking in self.sudo().fleet_preventive_id:
            if len(tracking.request_ids._filtered_pending_preventive()) > 1:
                raise UserError(
                    _(
                        "%s already has an open preventive request. Complete or "
                        "cancel it before opening another one.",
                        tracking.vehicle_id.display_name,
                    )
                )

    @api.ondelete(at_uninstall=False)
    def _unlink_except_completed_preventive(self):
        if self._filtered_completed_preventive():
            raise UserError(_("A completed preventive request cannot be deleted."))

    def _check_completed_preventive_change(self, vals):
        if not self._filtered_completed_preventive():
            return
        if vals.get("archive"):
            raise UserError(
                _(
                    "A completed preventive request cannot be cancelled. A fleet "
                    "manager must move it back to an open stage first."
                )
            )
        if "stage_id" not in vals:
            return
        stage = self.env["maintenance.stage"].browse(vals["stage_id"])
        scrap_stage = self.env.ref("maintenance.stage_4", raise_if_not_found=False)
        if stage.done and stage != scrap_stage:
            return
        if not self.env.su and not self.env.user.has_group("fleet.fleet_group_manager"):
            raise AccessError(
                _(
                    "Only a fleet manager can reopen or discard a completed "
                    "preventive request."
                )
            )

    def _join_current_schedule(self):
        """A request that is pending again belongs to the current schedule."""
        for request in self.sudo():
            tracking = request.fleet_preventive_id
            if (
                tracking
                and not request.archive
                and not request.stage_id.done
                and request.fleet_preventive_revision != tracking.target_revision
            ):
                if request.search_count(
                    [
                        ("fleet_preventive_id", "=", tracking.id),
                        (
                            "fleet_preventive_plan_id",
                            "=",
                            request.fleet_preventive_plan_id.id,
                        ),
                        (
                            "fleet_preventive_target",
                            "=",
                            request.fleet_preventive_target,
                        ),
                        ("fleet_preventive_revision", "=", tracking.target_revision),
                    ]
                ):
                    raise UserError(
                        _(
                            "A newer preventive request already covers this milestone. "
                            "Use it instead of reopening this one."
                        )
                    )
                super(MaintenanceRequest, request).write(
                    {"fleet_preventive_revision": tracking.target_revision}
                )
        return True

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            tracking_id = vals.get(
                "fleet_preventive_id",
                self.env.context.get("default_fleet_preventive_id"),
            )
            if not tracking_id:
                continue
            tracking = self.env["fleet.vehicle.preventive"].browse(tracking_id)
            tracking.check_access_rights("write")
            tracking.check_access_rule("write")
            company = tracking.company_id or self.env.company
            if (
                not tracking.active
                or not tracking.vehicle_active
                or tracking.status == "missing"
                or vals.get("company_id", company.id) != company.id
            ):
                raise ValidationError(
                    _("This vehicle is not ready for a preventive request.")
                )
            tracking._check_plan_has_cycles()

            cycles = tracking.next_cycle_ids
            services = dict.fromkeys(
                line.strip()
                for cycle in cycles
                for line in (cycle.checklist or "").splitlines()
                if line.strip()
            )
            description = False
            if services:
                notes = [
                    _(
                        "For items marked [T], confirm the replacement interval "
                        "in the manufacturer's manual."
                    )
                ]
                if not tracking.plan_id._cycles_matching_milestone(
                    tracking.next_service_reading
                ):
                    notes.insert(
                        0,
                        _(
                            "This milestone does not match any cycle of the plan, so "
                            "only the basic services are listed. Check whether "
                            "complementary services are due."
                        ),
                    )
                description = Markup("%s<ul>%s</ul>") % (
                    Markup("").join(Markup("<p>%s</p>") % note for note in notes),
                    Markup("").join(Markup("<li>%s</li>") % line for line in services),
                )
            vals.update(
                {
                    "company_id": company.id,
                    "maintenance_type": "preventive",
                    "fleet_preventive_id": tracking.id,
                    "fleet_preventive_plan_id": tracking.plan_id.id,
                    "fleet_preventive_target": tracking.next_service_reading,
                    "fleet_preventive_revision": tracking.target_revision,
                    "name": _(
                        "Preventive maintenance - %s", tracking.vehicle_id.display_name
                    ),
                    "description": description,
                }
            )
        requests = super().create(vals_list)
        requests._filtered_pending_preventive()._check_single_pending_preventive()
        return requests

    def write(self, vals):
        link_fields = {
            "fleet_preventive_id",
            "fleet_preventive_plan_id",
            "fleet_preventive_target",
            "fleet_preventive_revision",
        }
        if link_fields & vals.keys() or (
            {"company_id", "maintenance_type"} & vals.keys()
            and any(
                vals.get("company_id", request.company_id.id) != request.company_id.id
                or vals.get("maintenance_type", request.maintenance_type)
                != request.maintenance_type
                for request in self.filtered("fleet_preventive_id")
            )
        ):
            raise ValidationError(
                _(
                    "The vehicle, plan, milestone, company and type are fixed "
                    "for a fleet preventive request."
                )
            )
        if "stage_id" in vals or vals.get("archive"):
            self._check_completed_preventive_change(vals)
        may_reopen = self.browse()
        if "stage_id" in vals or "archive" in vals:
            may_reopen = self - self._filtered_pending_preventive()
        result = super().write(vals)
        if "stage_id" in vals or "archive" in vals:
            self._join_current_schedule()
            may_reopen._filtered_pending_preventive()._check_single_pending_preventive()
        return result
