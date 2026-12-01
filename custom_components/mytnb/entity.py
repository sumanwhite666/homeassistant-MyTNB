"""Base entity for the Tenaga Nasional (myTNB) integration."""

from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity import EntityDescription
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .api import AccountData
from .const import DOMAIN
from .coordinator import MyTNBCoordinator


class MyTNBEntity(CoordinatorEntity[MyTNBCoordinator]):
    """Base entity attached to a specific TNB Contract Account device."""

    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: MyTNBCoordinator,
        ca_number: str,
        description: EntityDescription,
    ) -> None:
        """Initialize the entity."""
        super().__init__(coordinator)
        self._ca_number = ca_number
        self.entity_description = description
        self._attr_unique_id = f"{ca_number}_{description.key}"

        acc = self._account
        meter_label = f"Smart Meter ({acc.smart_meter_code})" if acc and acc.smart_meter_code else "Standard Meter"
        if acc and acc.is_prepayment:
            meter_label = "Prepayment Meter"
        name = f"MyTNB {acc.account_name} ({ca_number})" if acc else f"MyTNB ({ca_number})"
        model = f"{meter_label} · {acc.rate_category}" if acc and acc.rate_category else meter_label

        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, ca_number)},
            name=name,
            manufacturer="Tenaga Nasional Berhad",
            model=model,
            serial_number=ca_number,
        )

    @property
    def _account(self) -> AccountData | None:
        if self.coordinator.data is None:
            return None
        return self.coordinator.data.accounts.get(self._ca_number)
