import pytest

from agentrellis.otlp import translate_otlp_traces


@pytest.mark.parametrize(
    ("document", "message"),
    [
        ({"resourceSpans": [{"resource": None}]}, "resource must be an object"),
        ({"resourceSpans": [{"resource": {"attributes": {}}}]}, "attributes must be an array"),
        ({"resourceSpans": [{"scopeSpans": {}}]}, "scopeSpans must be an array"),
        ({"resourceSpans": [{"scopeSpans": [{"spans": {}}]}]}, "spans must be an array"),
        (
            {"resourceSpans": [{"scopeSpans": [{"spans": [{
                "attributes": [{"key": "agentrellis.task.id", "value": []}]
            }]}]}]},
            "attribute values must be objects",
        ),
        (
            {"resourceSpans": [{"scopeSpans": [{"spans": [{
                "attributes": [{"key": "agentrellis.task.id", "value": {
                    "arrayValue": {"values": [None]}
                }}]
            }]}]}]},
            "arrayValue entries must be objects",
        ),
    ],
)
def test_malformed_nested_otlp_shapes_raise_validation_errors(document, message):
    with pytest.raises(ValueError, match=message):
        translate_otlp_traces(document)
