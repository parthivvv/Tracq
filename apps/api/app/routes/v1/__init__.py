from __future__ import annotations

from fastapi import APIRouter

from app.routes.v1.agents import router as agents_router
from app.routes.v1.auth import router as auth_router
from app.routes.v1.autonomous_agents import router as autonomous_agents_router
from app.routes.v1.bindings import router as bindings_router
from app.routes.v1.change_sets import router as change_sets_router
from app.routes.v1.clusters import router as clusters_router
from app.routes.v1.contracts import router as contracts_router
from app.routes.v1.dashboard import router as dashboard_router
from app.routes.v1.conversations import router as conversations_router
from app.routes.v1.events import router as events_router
from app.routes.v1.fault_taxonomy import router as fault_taxonomy_router
from app.routes.v1.gate_decisions import router as gate_decisions_router
from app.routes.v1.github_webhooks import router as github_webhooks_router
from app.routes.v1.health import router as health_router
from app.routes.v1.issues import router as issues_router
from app.routes.v1.orgs import router as orgs_router
from app.routes.v1.proactive import router as proactive_router
from app.routes.v1.run_plans import router as run_plans_router
from app.routes.v1.simulation import router as simulation_router
from app.routes.v1.test_plans import router as test_plans_router
from app.routes.v1.tests import router as tests_router
from app.routes.v1.traces import router as traces_router
from app.routes.v1.world_model import router as world_model_router

api_router = APIRouter(prefix="/api/v1")
api_router.include_router(health_router)
api_router.include_router(auth_router)
api_router.include_router(orgs_router)
api_router.include_router(agents_router)
api_router.include_router(traces_router)
api_router.include_router(contracts_router)
api_router.include_router(tests_router)
api_router.include_router(simulation_router)
api_router.include_router(world_model_router)
api_router.include_router(fault_taxonomy_router)
api_router.include_router(conversations_router)
api_router.include_router(test_plans_router)
api_router.include_router(autonomous_agents_router)
api_router.include_router(events_router)
api_router.include_router(github_webhooks_router)
api_router.include_router(bindings_router)
api_router.include_router(change_sets_router)
api_router.include_router(run_plans_router)
api_router.include_router(gate_decisions_router)
api_router.include_router(issues_router)
api_router.include_router(clusters_router)
api_router.include_router(proactive_router)
api_router.include_router(dashboard_router)
