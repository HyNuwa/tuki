"""Verified complete-sequence assistant masks; no model allocation or truncation."""
import hashlib
import json


class LengthError(ValueError):
    def __init__(self, tokens):
        super().__init__("sequence_too_long")
        self.tokens = tokens


def encode_row(tokenizer, messages, max_length):
    if not messages or messages[-1]["role"] != "assistant" or not messages[-1]["content"]:
        raise ValueError("empty_assistant_target")
    target = messages[-1]["content"]
    sentinel = "__ASSISTANT_BOUNDARY_" + hashlib.sha256(json.dumps(messages, sort_keys=True).encode()).hexdigest() + "__"
    if any(sentinel in m["content"] for m in messages):
        raise ValueError("boundary_collision")
    options = {"tokenize": False, "add_generation_prompt": False, "enable_thinking": False}
    complete = tokenizer.apply_chat_template(messages, **options)
    marked = tokenizer.apply_chat_template(messages[:-1] + [{"role": "assistant", "content": sentinel}], **options)
    if marked.count(sentinel) != 1:
        raise ValueError("template_boundary_not_unique")
    prefix, suffix = marked.split(sentinel)
    eos = tokenizer.eos_token
    if complete != prefix + target + suffix or not eos or not suffix.startswith(eos):
        raise ValueError("template_boundary_mismatch")
    encoded = tokenizer(complete, add_special_tokens=False, return_offsets_mapping=True)
    templated = tokenizer.apply_chat_template(messages, tokenize=True, add_generation_prompt=False, enable_thinking=False)
    template_ids = templated["input_ids"] if hasattr(templated, "keys") else templated
    ids = encoded["input_ids"]
    if ids != template_ids:
        raise ValueError("complete_sequence_mismatch")
    if len(ids) > max_length:
        raise LengthError(len(ids))
    start, end = len(prefix), len(prefix) + len(target)
    stop = end + len(eos)
    labels, covered, eos_tokens = [], set(), []
    for token, (left, right) in zip(ids, encoded["offset_mapping"]):
        overlaps = left < stop and start < right
        inside = start <= left < right <= stop
        if overlaps and not inside:
            raise ValueError("token_crosses_supervision_boundary")
        labels.append(token if inside else -100)
        if inside:
            covered.update(range(left, right))
            if left >= end:
                eos_tokens.append(token)
    if covered != set(range(start, stop)) or eos_tokens != [tokenizer.eos_token_id] or not any(v != -100 for v in labels):
        raise ValueError("incomplete_supervision")
    return {"input_ids": ids, "attention_mask": [1] * len(ids), "labels": labels}


def pad_features(features, pad_id):
    if not features or type(pad_id) is not int:
        raise ValueError("invalid_batch")
    size = max(len(f["input_ids"]) for f in features)
    result = {"input_ids": [], "attention_mask": [], "labels": []}
    for feature in features:
        ids, labels, attention = (feature[k] for k in ("input_ids", "labels", "attention_mask"))
        if not ids or not len(ids) == len(labels) == len(attention) or not any(x != -100 for x in labels):
            raise ValueError("invalid_supervised_batch")
        if any(a != 1 or y not in (-100, x) for x, y, a in zip(ids, labels, attention)):
            raise ValueError("invalid_supervised_batch")
        padding = size - len(ids)
        result["input_ids"].append(ids + [pad_id] * padding)
        result["attention_mask"].append(attention + [0] * padding)
        result["labels"].append(labels + [-100] * padding)
    return result
