"""Pure production-entry checks. UI billing mismatch is not a stop condition."""
from datetime import datetime, timezone


def require(ok, reason):
    if not ok:raise ValueError(reason)


def moment(text):
    value=datetime.fromisoformat(text)
    require(value.tzinfo is not None,'entry_timezone_required')
    return value.astimezone(timezone.utc)


def validate(contract, evidence, now):
    require(now.tzinfo is not None,'entry_timezone_required')
    require(contract['mode'] in {'offline_validation','live'},'entry_mode')
    require(contract['scope']==evidence['scope'],'entry_scope_changed')
    require(evidence['inputs_verified'] is True and evidence['code_verified'] is True and
            evidence['history_verified'] is True,'entry_binding_required')
    if contract['mode']=='offline_validation':return
    require(evidence['synthetic_only'] is False,'synthetic_evidence_cannot_authorize_live')
    require(evidence['baseline_backup_complete'] is True and evidence['textgrid_backup_complete'] is True and
            evidence['textgrid_verified_objects']==431 and evidence['textgrid_total_remote_objects']==432 and
            evidence['textgrid_last_zip_crc'] is True and evidence['textgrid_exact_remote_set'] is True,'backup_completion_required')
    require(evidence['paid_account_key_matched'] is True and evidence['with_sense_rate_evidence_verified'] is True,
            'paid_account_rate_binding_required')
    observed=moment(evidence['quota_observed_at']);current=now.astimezone(timezone.utc)
    require(0 <= (current-observed).total_seconds() <= contract['quota_max_age_seconds'],'quota_observation_expired')
    require(current < moment(contract['stop_before']) <= moment(evidence['usage_rights_end']), 'usage_rights_period_expired')
    require(type(evidence['available_units']) is int and 0 < contract['authorized_units'] <= evidence['available_units'],
            'authorized_units_exceed_available')
    require(evidence['additional_purchase_authorized'] is False and
            contract['automatic_purchase'] is False,'automatic_purchase_prohibited')
    require(evidence['live_response_coordinate_probe_passed'] is True and
            evidence['safe_runner_validation_passed'] is True,'production_validation_required')
    # A mismatch in the UI's usage display is deliberately not consulted here.
