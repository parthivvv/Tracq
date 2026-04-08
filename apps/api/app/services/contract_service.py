from __future__ import annotations

from uuid import UUID

import yaml
from sqlalchemy.ext.asyncio import AsyncSession

from app.exceptions import BadRequestError, NotFoundError
from app.models.contract import ContractStatus
from app.repositories.contract_repo import ContractRepository
from app.services.contract_diff import diff_contracts
from app.services.contract_inference import infer_contract_from_traces


class ContractService:
    def __init__(self, db: AsyncSession):
        self.db = db
        self.contracts = ContractRepository(db)

    async def infer_contract(self, org_id: UUID, agent_id: UUID) -> dict:
        inference = infer_contract_from_traces(org_id, agent_id)

        existing = await self.contracts.get_latest_for_agent(org_id, agent_id)
        parent_id = existing.id if existing else None

        change_summary = "Initial inference" if not existing else "Re-inferred from traces"
        if existing:
            diffs = diff_contracts(existing.yaml_content, inference["yaml_content"])
            if diffs:
                change_summary = "; ".join(f"{d['path']}: {d['change']}" for d in diffs[:5])

        contract = await self.contracts.create(
            org_id=org_id,
            agent_id=agent_id,
            yaml_content=inference["yaml_content"],
            parsed=inference["contract"],
            inferred_from_traces=inference["trace_count"],
            parent_version_id=parent_id,
            change_summary=change_summary,
        )

        return self._to_response(contract)

    async def get_contract(self, org_id: UUID, contract_id: UUID) -> dict:
        contract = await self.contracts.get_by_id(contract_id, org_id)
        if not contract:
            raise NotFoundError("Contract", str(contract_id))
        return self._to_response(contract)

    async def get_latest(self, org_id: UUID, agent_id: UUID) -> dict:
        contract = await self.contracts.get_latest_for_agent(org_id, agent_id)
        if not contract:
            raise NotFoundError("Contract for agent", str(agent_id))
        return self._to_response(contract)

    async def list_contracts(self, org_id: UUID) -> list[dict]:
        contracts = await self.contracts.list_for_org(org_id)
        return [self._to_response(c) for c in contracts]

    async def list_versions(self, org_id: UUID, agent_id: UUID) -> list[dict]:
        versions = await self.contracts.list_versions(org_id, agent_id)
        return [self._to_response(v) for v in versions]

    async def update_contract(
        self,
        org_id: UUID,
        contract_id: UUID,
        yaml_content: str,
    ) -> dict:
        contract = await self.contracts.get_by_id(contract_id, org_id)
        if not contract:
            raise NotFoundError("Contract", str(contract_id))

        try:
            parsed = yaml.safe_load(yaml_content)
        except yaml.YAMLError as e:
            raise BadRequestError(f"Invalid YAML: {e}") from e

        if not isinstance(parsed, dict):
            raise BadRequestError("Contract must be a YAML mapping")

        new_contract = await self.contracts.create(
            org_id=org_id,
            agent_id=contract.agent_id,
            yaml_content=yaml_content,
            parsed=parsed,
            parent_version_id=contract.id,
            change_summary="Manual update",
        )
        return self._to_response(new_contract)

    async def promote_contract(self, org_id: UUID, contract_id: UUID) -> dict:
        contract = await self.contracts.get_by_id(contract_id, org_id)
        if not contract:
            raise NotFoundError("Contract", str(contract_id))
        if contract.status == ContractStatus.ENFORCED:
            raise BadRequestError("Contract is already enforced")

        contract = await self.contracts.update_status(
            contract,
            ContractStatus.ENFORCED,
        )
        return self._to_response(contract)

    async def diff_versions(
        self,
        org_id: UUID,
        contract_id: UUID,
    ) -> dict:
        contract = await self.contracts.get_by_id(contract_id, org_id)
        if not contract:
            raise NotFoundError("Contract", str(contract_id))

        if not contract.parent_version_id:
            return {"diffs": [], "message": "No previous version to diff against"}

        parent = await self.contracts.get_by_id(contract.parent_version_id, org_id)
        if not parent:
            return {"diffs": [], "message": "Parent version not found"}

        diffs = diff_contracts(parent.yaml_content, contract.yaml_content)
        return {
            "old_version": parent.version,
            "new_version": contract.version,
            "diffs": diffs,
        }

    @staticmethod
    def _to_response(contract: object) -> dict:
        return {
            "id": str(contract.id),
            "agent_id": str(contract.agent_id),
            "version": contract.version,
            "status": contract.status.value,
            "yaml_content": contract.yaml_content,
            "parsed": contract.parsed,
            "inferred_from_traces": contract.inferred_from_traces,
            "change_summary": contract.change_summary,
            "created_at": contract.created_at.isoformat(),
        }
