from datetime import datetime

from fastapi import APIRouter
from fastapi import Depends

from deps import get_orchestrator
from models import HealthResponse

router = APIRouter()


@router.get('/health', response_model=HealthResponse)
async def health_check(orchestrator=Depends(get_orchestrator)):
    return HealthResponse(
        status='healthy',
        timestamp=datetime.now().isoformat(),
        database='healthy',
        agent='healthy' if orchestrator else 'unhealthy',
    )

