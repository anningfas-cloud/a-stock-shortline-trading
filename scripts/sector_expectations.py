"""Pure research classifier; inputs must already be checked against a frozen plan."""
import json
import sys

def classify(*, phase, prior, has_frozen_plan, leader_met, relay_met,
             broad_negative, restoration_met, individual_repair):
    if phase not in {"auction", "intraday"} or prior not in {"active", "downgraded", "receding"}:
        raise ValueError("invalid phase or prior")
    if type(has_frozen_plan) is not bool:
        raise ValueError("has_frozen_plan must be a boolean")
    if any(x is not None and type(x) is not bool for x in
           (leader_met, relay_met, broad_negative, restoration_met, individual_repair)):
        raise ValueError("observations must be booleans or null")

    def result(status, rating, policy):
        return dict(status=status, rating=rating, prior=prior, policy=policy,
                    individual_repair=individual_repair)

    if not has_frozen_plan:
        return result("retrospective_only", None, "describe_only")
    if phase == "auction":
        return result("auction_only", None, "warn_only")
    if leader_met is False and relay_met is False and broad_negative is True:
        return result("confirmed", "receding", "cancel_sector_new_entry_plans")
    if prior != "active":
        if restoration_met is True and leader_met is True and relay_met is True and broad_negative is False:
            return result("confirmed", "restored", "independent_entry_plan_required")
        if (restoration_met is None or
                (restoration_met is True and None in (leader_met, relay_met, broad_negative))):
            return result("insufficient", None, "no_upgrade_on_unknown")
        return result("not_restored", prior,
                      "cancel_sector_new_entry_plans" if prior == "receding" else "core_only_no_followers")
    if leader_met is False and relay_met is False:
        return result("confirmed", "downgraded", "core_only_no_followers")
    if leader_met is None or relay_met is None or broad_negative is None:
        return result("insufficient", None, "no_upgrade_on_unknown")
    if leader_met is False and relay_met is True and broad_negative is False:
        return result("confirmed", "rotation", "no_downgrade")
    if leader_met is True and relay_met is True and broad_negative is False:
        return result("confirmed", "active", "independent_entry_plan_required")
    return result("mixed", None, "no_upgrade")

if __name__ == "__main__":
    print(json.dumps(classify(**json.load(sys.stdin))))
