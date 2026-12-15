# Copyright 2026 - TODAY, Escodoo
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
"""Fix the sign of deductible/withholding tax repartition lines.

Before this version, `l10n_br_coa_eiras` defined no
`l10n_br_coa.account.tax.group.account.template` records, so
`_update_repartition_lines` was never called for its taxes and they kept the
default +100 factor on both the invoice and refund `tax` repartition lines
instead of -100.
"""
import logging

from openupgradelib import openupgrade

_logger = logging.getLogger(__name__)


@openupgrade.migrate()
def migrate(env, version):
    taxes = (
        env["account.tax"]
        .with_context(active_test=False)
        .search(["|", ("deductible", "=", True), ("withholdable", "=", True)])
    )
    fixed = 0
    for tax in taxes:
        for repartition_lines in (
            tax.invoice_repartition_line_ids,
            tax.refund_repartition_line_ids,
        ):
            tax_line = repartition_lines.filtered(
                lambda line: line.repartition_type == "tax"
            )
            if len(tax_line) != 1:
                continue
            if tax_line.factor_percent == 100:
                tax_line.factor_percent = -100
                fixed += 1
    _logger.info(
        "l10n_br_coa_eiras: %s tax repartition lines fixed to factor -100", fixed
    )
