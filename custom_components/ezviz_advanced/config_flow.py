"""Interactive account login and reauthentication."""

import hashlib
from functools import partial
from typing import Any
from uuid import uuid4

import voluptuous as vol
from homeassistant.config_entries import (
    SOURCE_REAUTH,
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlowWithReload,
)
from homeassistant.const import CONF_CODE, CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import callback
from homeassistant.helpers.selector import (
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)
from pyezvizapi.client import EzvizClient
from pyezvizapi.exceptions import EzvizAuthVerificationCode, EzvizLoginError

from .api import session_credentials
from .const import (
    CONF_COLOR_DISABLED_BULBS,
    CONF_INSTALLATION_ID,
    CONF_REGION,
    CONF_TOKEN,
    DOMAIN,
    HTTP_TIMEOUT,
    REGIONS,
)
from .coordinator import CLOUD_ERRORS

LOGIN_ERRORS = {
    "incorrect_username": "invalid_auth",
    "incorrect_password": "invalid_auth",
    "incorrect_credentials": "invalid_auth",
    "verification_incorrect": "invalid_code",
    "verification_expired": "expired_code",
    "account_locked": "account_locked",
}


def _login(client: EzvizClient, code: str | None) -> dict[str, str]:
    client.login(sms_code=code, request_mfa=code is None)
    return session_credentials(client)


class EzvizAdvancedConfigFlow(ConfigFlow, domain=DOMAIN):
    """Set up a cloud account without saving its password."""

    VERSION = 1

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlowWithReload:
        return EzvizOptionsFlow()

    def __init__(self) -> None:
        self._client: EzvizClient | None = None
        self._account = ""
        self._region = REGIONS[0]
        self._installation_id = uuid4().hex

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Accept EZVIZ credentials and the verified regional API hostname."""
        errors: dict[str, str] = {}
        if user_input is not None:
            self._account = user_input[CONF_USERNAME].strip()
            self._region = user_input[CONF_REGION]
            if self._account and user_input[CONF_PASSWORD]:
                try:
                    self._client = await self.hass.async_add_executor_job(
                        partial(
                            EzvizClient,
                            self._account,
                            user_input[CONF_PASSWORD],
                            self._region,
                            timeout=HTTP_TIMEOUT,
                            feature_code=self._installation_id,
                        )
                    )
                except CLOUD_ERRORS:
                    errors["base"] = "cannot_connect"
                else:
                    return await self._async_authenticate()
            else:
                errors["base"] = "invalid_auth"
        return self._show_account(errors)

    def _show_account(self, errors: dict[str, str]) -> ConfigFlowResult:
        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema(
                {
                    vol.Required(
                        CONF_USERNAME, description={"suggested_value": self._account}
                    ): str,
                    vol.Required(CONF_PASSWORD): TextSelector(
                        TextSelectorConfig(type=TextSelectorType.PASSWORD)
                    ),
                    vol.Required(CONF_REGION, default=self._region): vol.In(REGIONS),
                }
            ),
            errors=errors,
        )

    async def async_step_reauth(self, entry_data: dict[str, Any]) -> ConfigFlowResult:
        """Reuse the installation identity when the session is revoked."""
        self._region = entry_data[CONF_REGION]
        self._installation_id = entry_data[CONF_INSTALLATION_ID]
        return await self.async_step_user()

    async def async_step_mfa(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Accept the code issued by the cloud."""
        if self._client is None:
            return self._show_account({"base": "expired_code"})
        if user_input is not None and (code := user_input[CONF_CODE].strip()):
            return await self._async_authenticate(code)
        return self._show_mfa(
            {"base": "invalid_code"} if user_input is not None else {}
        )

    def _show_mfa(self, errors: dict[str, str]) -> ConfigFlowResult:
        return self.async_show_form(
            step_id="mfa",
            data_schema=vol.Schema({vol.Required(CONF_CODE): str}),
            errors=errors,
        )

    @callback
    def async_remove(self) -> None:
        """Dispose of a pending verification session when the flow is removed."""
        if client := self._client:
            self._client = None
            self.hass.async_add_executor_job(client.close_session)

    async def _async_close(self) -> None:
        if client := self._client:
            self._client = None
            await self.hass.async_add_executor_job(client.close_session)

    async def _async_authenticate(self, code: str | None = None) -> ConfigFlowResult:
        assert self._client is not None
        try:
            token = await self.hass.async_add_executor_job(_login, self._client, code)
        except EzvizAuthVerificationCode as err:
            if code is not None:
                error = LOGIN_ERRORS.get(err.reason, "invalid_code")
                if error == "expired_code":
                    await self._async_close()
                    return self._show_account({"base": error})
                return self._show_mfa({"base": error})
            if err.code_sent:
                return self._show_mfa({})
            await self._async_close()
            return self._show_account({"base": "mfa_unavailable"})
        except EzvizLoginError as err:
            await self._async_close()
            key = "challenge_required" if "captcha" in err.reason else "login_rejected"
            return self._show_account({"base": LOGIN_ERRORS.get(err.reason, key)})
        except CLOUD_ERRORS:
            await self._async_close()
            return self._show_account({"base": "cannot_connect"})

        await self._async_close()
        identity = (
            f"id:{token['user_id']}"
            if "user_id" in token
            else f"login:{self._region}:{self._account.casefold()}"
        )
        await self.async_set_unique_id(hashlib.sha256(identity.encode()).hexdigest())
        data = {
            CONF_REGION: self._region,
            CONF_TOKEN: token,
            CONF_INSTALLATION_ID: self._installation_id,
        }
        if self.source == SOURCE_REAUTH:
            self._abort_if_unique_id_mismatch(reason="wrong_account")
            return self.async_update_reload_and_abort(
                self._get_reauth_entry(), data=data
            )

        self._abort_if_unique_id_configured()
        return self.async_create_entry(title="EZVIZ Advanced", data=data)


class EzvizOptionsFlow(OptionsFlowWithReload):
    """Select the bulbs allowed to use the experimental writes."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None):
        selected = self.config_entry.options.get(CONF_COLOR_DISABLED_BULBS, [])
        if user_input is not None:
            return self.async_create_entry(
                title="", data={**self.config_entry.options, **user_input}
            )

        coordinator = getattr(self.config_entry, "runtime_data", None)
        inventory = (coordinator.data or {}) if coordinator is not None else {}
        options = [
            SelectOptionDict(value=serial, label=f"{bulb.name} (…{serial[-4:]})")
            for serial, bulb in inventory.items()
            if bulb.color.configurable
        ]
        listed = {option["value"] for option in options}
        options.extend(
            SelectOptionDict(value=serial, label=f"EZVIZ (…{serial[-4:]})")
            for serial in selected
            if serial not in listed
        )
        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema(
                {
                    vol.Required(
                        CONF_COLOR_DISABLED_BULBS, default=list(selected)
                    ): SelectSelector(
                        SelectSelectorConfig(options=options, multiple=True)
                    ),
                }
            ),
        )
