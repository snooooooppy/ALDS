"""将订单、主数据和模拟结果作为一个整体切换，示例库只存在于内存。"""

from collections.abc import Callable
from threading import RLock
from uuid import uuid4

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import QueuePool

from alds.adapters.persistence.models import Base
from alds.adapters.persistence.repositories import DatasetRepository
from alds.adapters.spreadsheets.catalog import DatasetCatalog
from alds.application.datasets import DatasetService
from alds.application.orders import OrderSession
from alds.application.packing_jobs import PackingJobs
from alds.application.samples import load_sample_datasets, sample_orders
from alds.application.simulations import SimulationService, SimulationStore


class Workspace:
    def __init__(
        self,
        repository: DatasetRepository,
        engine: Engine | None = None,
        notify: Callable[[], None] | None = None,
    ):
        self.workspace_id = uuid4().hex
        self.engine = engine
        store = SimulationStore()
        catalog = DatasetCatalog()
        self.orders = OrderSession(store.expire_all)

        def master_changed() -> None:
            store.expire_all()
            if self.orders.temporary_sizes() and (products := repository.latest("pv")):
                self.orders.retire_completed_sizes(products.rows)

        self.expire_master = master_changed
        self.datasets = DatasetService(
            repository,
            catalog,
            on_change=notify or master_changed,
            orders=self.orders.rows,
            temporary_sizes=self.orders.temporary_sizes,
            sample=engine is not None,
        )
        if engine is not None:
            load_sample_datasets(repository, catalog)
            self.orders.replace(sample_orders())
        self.simulations = SimulationService(store, repository, self.orders)

    def close(self) -> None:
        self.simulations.worker.close()
        self.simulations.jobs.close()
        if self.engine is not None:
            self.engine.dispose()

    def resume(self) -> None:
        # Keep the original orders, saved simulations and reports, not stale preview jobs.
        self.simulations.worker.resume()
        self.simulations.jobs = PackingJobs()


class Workspaces:
    def __init__(self, repository: DatasetRepository, notify: Callable[[], None] | None = None):
        self.original = Workspace(repository, notify=notify)
        self.current = self.original
        self._lock = RLock()

    def switch(self, sample: bool) -> list[dict[str, str]]:
        with self._lock:
            target = self.original
            if sample:
                # One connection keeps the in-memory database shared across request threads.
                engine = create_engine(
                    "sqlite://",
                    poolclass=QueuePool,
                    pool_size=1,
                    max_overflow=0,
                    connect_args={"check_same_thread": False},
                )
                try:
                    Base.metadata.create_all(engine)
                    target = Workspace(DatasetRepository(sessionmaker(bind=engine)), engine)
                except Exception:
                    engine.dispose()
                    raise
            if self.current is not target:
                self.current.close()
                if target is self.original:
                    target.resume()
                self.current = target
            return target.orders.rows()

    def close(self) -> None:
        if self.current is not self.original:
            self.current.close()
        self.original.close()


class PersonalWorkspaces:
    """Share only the master repository. IDs come from verified server sessions."""

    def __init__(self, repository: DatasetRepository):
        self._repository = repository
        self._users: dict[tuple[int, str], Workspaces] = {}
        self._lock = RLock()

    def get(self, user_id: int, batch: str = "") -> Workspaces:
        key = (user_id, batch)
        with self._lock:
            if key not in self._users:
                spaces = Workspaces(self._repository, self.master_changed)
                if batch:
                    assert self._repository.journal
                    spaces.original.orders.restore(self._repository.journal, user_id, batch)
                    spaces.original.expire_master()
                self._users[key] = spaces
            return self._users[key]

    def master_changed(self) -> None:
        with self._lock:
            users = list(self._users.values())
        for user in users:
            user.original.expire_master()

    def close(self) -> None:
        for user in self._users.values():
            user.close()
