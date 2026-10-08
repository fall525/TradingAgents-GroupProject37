"""Real Bedrock SDK construction can query the AWS credential/metadata chain.

This test does not invoke a model. Install tradingagents[bedrock] to run it.
"""

import pytest

from tradingagents.llm_clients.factory import create_llm_client


@pytest.mark.live
@pytest.mark.unit
def test_construction_when_extra_installed(monkeypatch):
    pytest.importorskip("langchain_aws")
    import tradingagents.llm_clients.bedrock_client as bc
    monkeypatch.setattr(bc, "_BEDROCK_CLASS", None)
    monkeypatch.setenv("AWS_DEFAULT_REGION", "eu-west-1")
    llm = create_llm_client("bedrock", "us.anthropic.claude-sonnet-5").get_llm()
    assert type(llm).__name__ == "NormalizedChatBedrockConverse"
    assert llm.region_name == "eu-west-1"
