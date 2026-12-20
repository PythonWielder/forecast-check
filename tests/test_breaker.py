"""Runs the breaker exactly as deployed: the code is read out of infra/guard.yaml."""
import json
import re
import sys
import textwrap
import types
from pathlib import Path

import pytest

TEXT = (Path(__file__).parent.parent / "infra/guard.yaml").read_text(encoding="utf-8")
CODE = textwrap.dedent(re.search(r"ZipFile: \|\n(.*?)\n\n  BreakerRetries:", TEXT, re.S).group(1))


class Fake:
    def __init__(self, fail=()):
        self.paused, self.mail, self.updates, self.fail = [], [], [], fail

    def __call__(self, service):
        return self

    def put_function_concurrency(self, FunctionName, ReservedConcurrentExecutions):
        assert ReservedConcurrentExecutions == 0
        if FunctionName in self.fail:
            raise RuntimeError
        self.paused.append(FunctionName)

    def get_distribution_config(self, Id):
        return {"ETag": "e", "DistributionConfig": {"Enabled": True, "Comment": "kept"}}

    def update_distribution(self, **kw):
        self.updates.append(kw)

    def publish(self, **kw):
        self.mail.append(kw)


@pytest.fixture
def breaker(monkeypatch):
    monkeypatch.setitem(sys.modules, "boto3", types.SimpleNamespace(client=None))
    monkeypatch.setenv("ALERTS", "alerts")
    monkeypatch.setenv("DISTRIBUTION", "SITE")
    space = {}
    exec(CODE, space)
    return space["handler"]


def event(topic, message="budget text"):
    return {"Records": [{"Sns": {"TopicArn": "arn:forecast-check-" + topic, "Message": message}}]}


def alarm(function, state="ALARM"):
    return json.dumps({"NewStateValue": state, "Trigger": {"Dimensions": [{"name": "FunctionName", "value": function}]}})


def test_inline_code_fits_cloudformation_limit():
    assert len(CODE) < 4096


def test_usage_alarm_pauses_only_that_job(breaker):
    aws = Fake()
    breaker(event("pause-job", alarm("forecast-check-collect")), client=aws)
    assert aws.paused == ["forecast-check-collect"] and not aws.updates and len(aws.mail) == 1


@pytest.mark.parametrize("message", [alarm("other-site-function"), alarm("forecast-check-collect", "OK")])
def test_other_projects_and_recoveries_are_ignored(breaker, message):
    aws = Fake()
    breaker(event("pause-job", message), client=aws)
    assert not aws.paused and not aws.mail


def test_project_limit_keeps_archive_and_site(breaker):
    aws = Fake()
    breaker(event("pause-all"), client=aws)
    assert aws.paused == ["forecast-check-collect", "forecast-check-transform", "forecast-check-health"] and not aws.updates


def test_account_limit_stops_everything_even_if_one_step_fails(breaker):
    aws = Fake(fail=("forecast-check-refresh",))
    breaker(event("shutdown"), client=aws)
    assert aws.paused == ["forecast-check-collect", "forecast-check-transform", "forecast-check-health"]
    assert aws.updates[0]["Id"] == "SITE" and aws.updates[0]["DistributionConfig"] == {"Enabled": False, "Comment": "kept"}
    assert aws.mail[0]["Subject"].startswith("URGENT") and len(aws.mail[0]["Subject"]) < 100
