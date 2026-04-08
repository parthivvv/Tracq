from __future__ import annotations

from tracq_contracts.schema import AgentContract, Permission, ToolSpec


def test_minimal_contract():
    contract = AgentContract(name="test-agent")
    assert contract.name == "test-agent"
    assert contract.version == "1.0"
    assert contract.tools == []
    assert contract.budget.max_cost_per_trace_usd == 1.0


def test_contract_with_tools():
    contract = AgentContract(
        name="support-agent",
        tools=[
            ToolSpec(name="search_kb", permissions=[Permission.READ]),
            ToolSpec(name="create_ticket", permissions=[Permission.READ, Permission.WRITE]),
        ],
    )
    assert contract.tool_names() == ["search_kb", "create_ticket"]
    assert contract.has_write_permissions() is True


def test_contract_readonly():
    contract = AgentContract(
        name="reader",
        tools=[ToolSpec(name="search", permissions=[Permission.READ])],
    )
    assert contract.has_write_permissions() is False
