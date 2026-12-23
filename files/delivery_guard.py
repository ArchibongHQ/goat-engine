"""PROD-012: pre-send delivery guard.

The delivery ledger records what was sent. This guard runs before a
send and refuses, with plain reasons, when the send would duplicate
an earlier receipt, when the file is too large for the channel,
when the receipt fields needed to prove delivery are missing, or
when Feeling Lucky would go anywhere except WhatsApp. It sends
nothing itself; the pipeline wiring that calls it belongs to the
pipeline lane.
"""

# Channel document limits in bytes. Telegram Bot API sendDocument
# accepts up to 50 MB. WhatsApp document messages accept up to
# 100 MB. A caller may pass a smaller limit; never a larger one
# silently, because the channel would reject the file mid-send.
CHANNEL_LIMITS = {
    "telegram": 50 * 1024 * 1024,
    "whatsapp": 100 * 1024 * 1024,
}
REQUIRED_RECEIPT_FIELDS = ("run_date", "artifact", "channel", "recipient")


def plan_delivery(*, run_date, artifact, channel, recipient,
                  size_bytes=None, prior_receipts=(),
                  limit_bytes=None):
    """Return {"allowed": bool, "reasons": [...], "key": tuple}.

    A send is allowed only when every check passes. Each refusal
    reason is a full plain sentence naming the exact problem.
    """
    reasons = []
    fields = {"run_date": run_date, "artifact": artifact,
              "channel": channel, "recipient": recipient}
    for name in REQUIRED_RECEIPT_FIELDS:
        if not str(fields.get(name) or "").strip():
            reasons.append(
                f"The receipt field {name} is missing, so this send "
                "could not be proven or deduplicated later.")
    channel_key = str(channel or "").strip().lower()
    if channel_key and channel_key not in CHANNEL_LIMITS:
        reasons.append(
            f"The channel {channel} has no known file size limit, "
            "so the send is refused rather than guessed.")
    name = str(artifact or "").strip().lower()
    if "feeling_lucky" in name or "feeling-lucky" in name:
        if channel_key != "whatsapp":
            reasons.append(
                "Feeling Lucky is WhatsApp only, so it must not be "
                f"sent on {channel or 'an unnamed channel'}.")
    limit = limit_bytes if limit_bytes is not None else \
        CHANNEL_LIMITS.get(channel_key)
    if size_bytes is None:
        reasons.append(
            "The file size is unknown, so the send is refused "
            "rather than risking a channel rejection mid-send.")
    elif limit is not None and size_bytes > limit:
        reasons.append(
            f"The file is {size_bytes} bytes, above the "
            f"{channel_key} limit of {limit} bytes, so it must be "
            "split or shrunk before sending.")
    key = (str(run_date or ""), str(artifact or ""),
           channel_key, str(recipient or ""))
    for receipt in prior_receipts or ():
        if not isinstance(receipt, dict):
            continue
        prior_key = (str(receipt.get("run_date") or ""),
                     str(receipt.get("artifact") or ""),
                     str(receipt.get("channel") or "").strip().lower(),
                     str(receipt.get("recipient") or ""))
        status = str(receipt.get("status") or "").strip().upper()
        if prior_key == key and status in ("SENT", "INTENDED",
                                           "AMBIGUOUS"):
            reasons.append(
                "An earlier receipt for this exact board, channel, "
                f"and recipient already exists with status {status}, "
                "so sending again could duplicate the delivery.")
            break
    return {"allowed": not reasons, "reasons": reasons, "key": key}
