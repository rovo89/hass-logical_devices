// The panel element Home Assistant mounts at /logical-devices. Owns the data
// (list + subscription), the routing between the tabs and the details page,
// the top bar, and the dialogs.
import {
  mdiAlertCircleOutline,
  mdiArrowLeft,
  mdiDelete,
  mdiLinkVariant,
  mdiLinkVariantOff,
  mdiMenu,
  mdiOpenInNew,
  mdiPencil,
  mdiPlus,
  mdiPuzzleOutline,
  mdiRefresh,
} from "@mdi/js";
import { css, html, LitElement, nothing, type PropertyValues } from "lit";
import { property, state } from "lit/decorators.js";
import { classMap } from "lit/directives/class-map.js";
import {
  deleteDevice,
  deleteProxy,
  fetchList,
  subscribeUpdates,
  unbindDevice,
  unbindProxy,
  updateEntityRegistryEntry,
} from "./api";
import "./components/ld-menu";
import type { MenuItem } from "./components/ld-menu";
import "./dialogs/ld-add-entity-dialog";
import type { AddedDetail } from "./dialogs/ld-add-entity-dialog";
import "./dialogs/ld-confirm-dialog";
import type { ConfirmParams } from "./dialogs/ld-confirm-dialog";
import "./dialogs/ld-connect-dialog";
import "./dialogs/ld-create-dialog";
import type { CreatedDetail } from "./dialogs/ld-create-dialog";
import "./dialogs/ld-edit-dialog";
import "./dialogs/ld-entity-source-dialog";
import {
  fireEvent,
  isDefined,
  navigate,
  renderButton,
  renderIconButton,
  renderSpinner,
  renderSvgIcon,
  showToast,
  defineElement,
} from "./elements";
import { createLocalize, languageOf, type Language, type LocalizeFunc } from "./localize";
import {
  boundProxies,
  compareNames,
  deviceName,
  proxySource,
  roleName,
  slugify,
  sourceDeviceIds,
} from "./model";
import type { AutoNamePlan } from "./naming";
import { fallbackStyles } from "./styles";
import {
  isWsError,
  type HomeAssistant,
  type ListResult,
  type LogicalDeviceInfo,
  type PanelInfo,
  type ProxyInfo,
  type Route,
} from "./types";
import {
  proxyDisplayName,
  type EntityActionDetail,
} from "./views/ld-device-details";
import "./views/ld-device-list";
import type { RoleActionDetail } from "./views/ld-device-list";
import "./views/ld-source-list";
import type { SourceActionDetail } from "./views/ld-source-list";

const PANEL_PATH = "/logical-devices";
const REFETCH_DEBOUNCE_MS = 150;
const PENDING_TIMEOUT_MS = 5000;
const RENAME_JOB_TIMEOUT_MS = 30000;
/** How long "Alle trennen" waits for the reload after one device before it goes on. */
const RELOAD_WAIT_MS = 5000;

type View =
  | { kind: "list" }
  | { kind: "sources" }
  | { kind: "details"; id: string };

type DialogSpec =
  | { kind: "create" }
  | { kind: "edit"; deviceId: string }
  | { kind: "connect"; roleId?: string; deviceId?: string }
  | { kind: "entity-source"; roleId: string; proxyId: string }
  | { kind: "add-entity"; roleId: string }
  | { kind: "confirm"; params: ConfirmParams };

interface PendingMark {
  since: number;
  updates: number;
}

interface RenameJob extends AutoNamePlan {
  roleId: string;
  created: number;
}

declare global {
  interface HTMLElementTagNameMap {
    "logical-devices-panel": LogicalDevicesPanel;
  }
}

// Registered in main.ts.
export class LogicalDevicesPanel extends LitElement {
  @property({ attribute: false }) public hass!: HomeAssistant;

  @property({ type: Boolean, reflect: true }) public narrow = false;

  @property({ attribute: false }) public route?: Route;

  @property({ attribute: false }) public panel?: PanelInfo;

  @state() private _list?: ListResult;

  @state() private _error?: string;

  @state() private _pending: Record<string, PendingMark> = {};

  @state() private _dialog?: DialogSpec;

  private _localize: LocalizeFunc = createLocalize(undefined);

  private _language?: Language;

  private _started = false;

  private _unsubscribe?: () => Promise<void>;

  private _refetchTimer?: ReturnType<typeof setTimeout>;

  private _fetching = 0;

  private _notFoundRetries = 0;

  private _renameJobs: RenameJob[] = [];

  private _renaming = false;

  /** Callbacks for the next "updated" event, see `_nextUpdate`. */
  private _updateWaiters = new Set<() => void>();

  private _navigatedWithin = false;

  // --- lifecycle ----------------------------------------------------------------

  public connectedCallback() {
    super.connectedCallback();
    if (this.hasUpdated && this.hass) {
      this._start();
    }
  }

  public disconnectedCallback() {
    super.disconnectedCallback();
    this._stop();
  }

  protected willUpdate(changed: PropertyValues) {
    super.willUpdate(changed);
    if (changed.has("hass") && this.hass) {
      const language = languageOf(this.hass);
      if (language !== this._language) {
        this._language = language;
        this._localize = createLocalize(this.hass);
      }
    }
  }

  protected updated(changed: PropertyValues) {
    super.updated(changed);
    if (changed.has("hass") && this.hass && !this._started) {
      this._start();
    }
    if (changed.has("route") || changed.has("_list")) {
      this._checkRoute();
    }
    // The registry entries of new proxies can arrive in `hass` after the last
    // refetch; the rename jobs wait for them.
    if (changed.has("hass") && this._renameJobs.length && this._list) {
      void this._runRenameJobs(this._list);
    }
  }

  private _start() {
    if (this._started) {
      return;
    }
    this._started = true;
    void this._fetch();
    void this._subscribe();
    this.hass.connection.addEventListener("ready", this._resubscribe);
  }

  private _stop() {
    this._started = false;
    this.hass?.connection.removeEventListener("ready", this._resubscribe);
    if (this._refetchTimer) {
      clearTimeout(this._refetchTimer);
      this._refetchTimer = undefined;
    }
    void this._unsubscribe?.();
    this._unsubscribe = undefined;
  }

  private async _subscribe() {
    try {
      this._unsubscribe = await subscribeUpdates(this.hass, this._onUpdated);
    } catch (error) {
      console.warn("logical-devices-panel: subscribe failed", error);
    }
  }

  private _resubscribe = () => {
    this._unsubscribe = undefined;
    void this._subscribe();
    this._scheduleRefetch();
  };

  private _onUpdated = () => {
    // The backend sends "updated" once at save (before the command's result,
    // so usually before the mark is set) and once after the reload.
    const next: Record<string, PendingMark> = {};
    for (const [id, mark] of Object.entries(this._pending)) {
      next[id] = { ...mark, updates: mark.updates + 1 };
    }
    this._pending = next;
    for (const waiter of [...this._updateWaiters]) {
      waiter();
    }
    this._scheduleRefetch();
  };

  /**
   * Resolves with the next "updated" event, or after `timeoutMs`. Called right
   * after a command's result, the event is the one that follows the reload.
   */
  private _nextUpdate(timeoutMs = RELOAD_WAIT_MS): Promise<void> {
    return new Promise((resolve) => {
      const done = () => {
        clearTimeout(timer);
        this._updateWaiters.delete(done);
        resolve();
      };
      const timer = setTimeout(done, timeoutMs);
      this._updateWaiters.add(done);
    });
  }

  private _scheduleRefetch() {
    if (this._refetchTimer) {
      clearTimeout(this._refetchTimer);
    }
    this._refetchTimer = setTimeout(() => {
      this._refetchTimer = undefined;
      void this._fetch();
    }, REFETCH_DEBOUNCE_MS);
  }

  private async _fetch() {
    this._fetching++;
    try {
      const list = await fetchList(this.hass);
      this._list = list;
      this._error = undefined;
      this._notFoundRetries = 0;
      this._settlePending(list);
      void this._runRenameJobs(list);
    } catch (error) {
      if (!this._list) {
        this._error = isWsError(error) ? error.message : String(error);
      } else if (
        isWsError(error) &&
        error.code === "not_found" &&
        this._notFoundRetries < 5
      ) {
        // The config entry is reloading; its setup sends "updated" when done,
        // this retry only covers a missed event.
        this._notFoundRetries++;
        setTimeout(() => this._scheduleRefetch(), 1000);
      }
    } finally {
      this._fetching--;
    }
  }

  // --- pending marks ------------------------------------------------------------

  private _markPending(roleId: string) {
    this._pending = {
      ...this._pending,
      [roleId]: { since: Date.now(), updates: 0 },
    };
    setTimeout(() => {
      const mark = this._pending[roleId];
      if (mark && Date.now() - mark.since >= PENDING_TIMEOUT_MS - 50) {
        const { [roleId]: _removed, ...rest } = this._pending;
        this._pending = rest;
      }
    }, PENDING_TIMEOUT_MS);
  }

  /**
   * Drop pending marks of roles whose proxies are all up again, once at least
   * one "updated" event (the post-reload one) arrived after the mark.
   */
  private _settlePending(list: ListResult) {
    let changed = false;
    const next = { ...this._pending };
    for (const [id, mark] of Object.entries(next)) {
      const role = list.logical_devices.find((item) => item.id === id);
      if (!role || mark.updates < 1) {
        continue;
      }
      const settled =
        role.proxies.every(
          (proxy) =>
            proxy.entity_id &&
            this.hass.states[proxy.entity_id] &&
            (!proxy.bound ||
              this.hass.states[proxy.entity_id]!.state !== "unavailable"),
        );
      if (settled) {
        delete next[id];
        changed = true;
      }
    }
    if (changed) {
      this._pending = next;
    }
  }

  // --- auto naming after creation -----------------------------------------------

  private _queueRename(roleId: string, plan: AutoNamePlan) {
    this._renameJobs.push({ ...plan, roleId, created: Date.now() });
  }

  private async _runRenameJobs(list: ListResult) {
    if (this._renaming) {
      return;
    }
    this._renaming = true;
    try {
      await this._runDueRenameJobs(list);
    } finally {
      this._renaming = false;
    }
  }

  private async _runDueRenameJobs(list: ListResult) {
    const now = Date.now();
    const due = this._renameJobs.filter((job) => {
      const role = list.logical_devices.find((item) => item.id === job.roleId);
      return (
        !!role &&
        role.proxies.length > 0 &&
        // A list fetched before the save may not have the new proxy yet.
        job.entities.every(
          (entry) =>
            !entry.proxy_id ||
            role.proxies.some((proxy) => proxy.id === entry.proxy_id),
        ) &&
        role.proxies.every(
          (proxy) => proxy.entity_id && this.hass.entities[proxy.entity_id],
        )
      );
    });
    this._renameJobs = this._renameJobs.filter(
      (job) => !due.includes(job) && now - job.created < RENAME_JOB_TIMEOUT_MS,
    );
    for (const job of due) {
      const role = list.logical_devices.find((item) => item.id === job.roleId)!;
      await this._applyNames(role, job);
    }
  }

  private async _applyNames(role: LogicalDeviceInfo, plan: AutoNamePlan) {
    const t = this._localize;
    const deviceSlug = slugify(plan.deviceName);
    for (const proxy of role.proxies) {
      const entry = plan.entities.find((item) =>
        item.proxy_id
          ? item.proxy_id === proxy.id
          : item.backing_entity_id === proxy.backing_entity_id,
      );
      if (!proxy.entity_id || !entry || entry.kind === "other") {
        continue;
      }
      const name =
        entry.kind === "main"
          ? ""
          : entry.kind === "power"
            ? t("name.power")
            : t("name.energy");
      const objectId =
        entry.kind === "main" ? deviceSlug : `${deviceSlug}_${slugify(name)}`;
      const newEntityId = `${proxy.platform}.${objectId}`;
      const taken =
        newEntityId !== proxy.entity_id &&
        (this.hass.states[newEntityId] !== undefined ||
          this.hass.entities[newEntityId] !== undefined);
      try {
        await updateEntityRegistryEntry(this.hass, proxy.entity_id, {
          name,
          ...(taken || newEntityId === proxy.entity_id
            ? {}
            : { new_entity_id: newEntityId }),
        });
      } catch (error) {
        showToast(
          this,
          t("error.rename_failed", {
            message: isWsError(error) ? error.message : String(error),
          }),
        );
        return;
      }
    }
    this._scheduleRefetch();
  }

  // --- routing ------------------------------------------------------------------

  private get _view(): View {
    const path = this.route?.path ?? "";
    const match = /^\/device\/([^/]+)/.exec(path);
    if (match) {
      return { kind: "details", id: match[1]! };
    }
    if (path.startsWith("/sources")) {
      return { kind: "sources" };
    }
    return { kind: "list" };
  }

  private _checkRoute() {
    const view = this._view;
    if (
      view.kind === "details" &&
      this._list &&
      this._fetching === 0 &&
      !this._pending[view.id] &&
      !this._list.logical_devices.some((role) => role.id === view.id)
    ) {
      navigate(PANEL_PATH, true);
      showToast(this, this._localize("error.device_not_found"));
    }
  }

  private _goTo(path: string) {
    this._navigatedWithin = true;
    navigate(path);
  }

  private _back = () => {
    if (this._navigatedWithin) {
      this._navigatedWithin = false;
      history.back();
    } else {
      navigate(PANEL_PATH);
    }
  };

  // --- render -------------------------------------------------------------------

  protected render() {
    const t = this._localize;
    const view = this._view;
    const roles = this._sortedRoles();
    const detailsRole =
      view.kind === "details"
        ? roles.find((role) => role.id === view.id)
        : undefined;
    const title =
      view.kind === "details"
        ? detailsRole
          ? roleName(this.hass, detailsRole, t)
          : ""
        : t("panel.title");

    const navigation =
      view.kind === "details"
        ? isDefined("ha-icon-button-arrow-prev")
          ? html`<ha-icon-button-arrow-prev
              slot="navigationIcon"
              .label=${t("common.back")}
              @click=${this._back}
            ></ha-icon-button-arrow-prev>`
          : renderIconButton({
              slot: "navigationIcon",
              path: mdiArrowLeft,
              label: t("common.back"),
              onClick: this._back,
            })
        : isDefined("ha-menu-button")
          ? html`<ha-menu-button slot="navigationIcon"></ha-menu-button>`
          : this.narrow || this.hass?.dockedSidebar === "always_hidden"
            ? renderIconButton({
                slot: "navigationIcon",
                path: mdiMenu,
                label: t("common.menu"),
                onClick: () => fireEvent(this, "hass-toggle-menu"),
              })
            : nothing;

    const menu = html`<ld-menu
      slot="actionItems"
      .items=${this._topMenuItems(view, roles, detailsRole)}
      .label=${t("common.menu")}
      @menu-action=${(ev: CustomEvent<{ id: string }>) =>
        this._topMenuAction(ev.detail.id, detailsRole)}
    ></ld-menu>`;

    const tabs = view.kind === "details" ? nothing : this._renderTabs(view);
    const content = this._renderContent(view, roles, detailsRole);

    const body = isDefined("ha-top-app-bar-fixed")
      ? html`<ha-top-app-bar-fixed ?narrow=${this.narrow}>
          ${navigation}
          <span slot="title">${title}</span>
          ${menu}
          ${tabs === nothing ? nothing : html`<div slot="subRow" class="tabs">${tabs}</div>`}
          <div class="content">${content}</div>
        </ha-top-app-bar-fixed>`
      : html`<div class="frame">
          <header class="bar">
            <div class="bar-row">
              ${navigation}
              <span class="bar-title nowrap">${title}</span>
              <span class="bar-actions">${menu}</span>
            </div>
            ${tabs === nothing ? nothing : html`<div class="tabs">${tabs}</div>`}
          </header>
          <div class="content scroll">${content}</div>
        </div>`;

    return html`${body}${this._renderDialog(roles)}`;
  }

  private _sortedRoles(): LogicalDeviceInfo[] {
    if (!this._list || !this.hass) {
      return [];
    }
    const t = this._localize;
    return [...this._list.logical_devices].sort((a, b) =>
      compareNames(roleName(this.hass, a, t), roleName(this.hass, b, t)),
    );
  }

  private _renderTabs(view: View) {
    const t = this._localize;
    const active = view.kind === "sources" ? "sources" : "devices";
    if (isDefined("ha-tab-group") && isDefined("ha-tab-group-tab")) {
      return html`<ha-tab-group
        .active=${active}
        @wa-tab-show=${(ev: CustomEvent<{ name: string }>) =>
          this._showTab(ev.detail.name)}
      >
        <ha-tab-group-tab slot="nav" panel="devices" .active=${active === "devices"}
          >${t("tab.devices")}</ha-tab-group-tab
        >
        <ha-tab-group-tab slot="nav" panel="sources" .active=${active === "sources"}
          >${t("tab.sources")}</ha-tab-group-tab
        >
      </ha-tab-group>`;
    }
    const tab = (name: string, label: string) =>
      html`<button
        type="button"
        role="tab"
        class=${classMap({ tab: true, active: active === name })}
        aria-selected=${active === name ? "true" : "false"}
        @click=${() => this._showTab(name)}
      >
        ${label}
      </button>`;
    return html`<nav role="tablist" class="tablist">
      ${tab("devices", t("tab.devices"))} ${tab("sources", t("tab.sources"))}
    </nav>`;
  }

  private _showTab(name: string) {
    const target = name === "sources" ? `${PANEL_PATH}/sources` : PANEL_PATH;
    const current = this._view.kind === "sources" ? `${PANEL_PATH}/sources` : PANEL_PATH;
    if (target !== current) {
      navigate(target);
    }
  }

  private _renderContent(
    view: View,
    roles: LogicalDeviceInfo[],
    detailsRole: LogicalDeviceInfo | undefined,
  ) {
    const t = this._localize;
    if (this._error) {
      return this._renderErrorCard();
    }
    if (!this._list) {
      return html`<div class="loading">${renderSpinner(48)}</div>`;
    }
    switch (view.kind) {
      case "sources":
        return html`<ld-source-list
          .hass=${this.hass}
          .narrow=${this.narrow}
          .roles=${roles}
          .entryId=${this._list.entry_id}
          .localize=${t}
          @ld-action=${this._handleAction}
          @ld-source-action=${this._handleSourceAction}
        ></ld-source-list>`;
      case "details":
        if (!detailsRole) {
          return html`<div class="loading">${renderSpinner(48)}</div>`;
        }
        return html`<ld-device-details
          .hass=${this.hass}
          .narrow=${this.narrow}
          .logicalDevice=${detailsRole}
          .pending=${view.id in this._pending}
          .localize=${t}
          @ld-action=${this._handleAction}
          @ld-entity-action=${this._handleEntityAction}
        ></ld-device-details>`;
      default:
        return html`${roles.length
            ? html`<ld-device-list
                .hass=${this.hass}
                .narrow=${this.narrow}
                .roles=${roles}
                .pending=${this._pending}
                .localize=${t}
                @ld-action=${this._handleAction}
              ></ld-device-list>`
            : this._renderEmptyState()}
          <div class="fab-space"></div>
          ${renderButton({
            class: "fab",
            label: this.narrow ? t("fab.create_short") : t("fab.create"),
            appearance: "accent",
            size: "l",
            iconPath: mdiPlus,
            onClick: () => {
              this._dialog = { kind: "create" };
            },
          })}`;
    }
  }

  private _renderEmptyState() {
    const t = this._localize;
    return html`<div class="empty">
      ${renderSvgIcon(mdiLinkVariant, { class: "empty-icon" })}
      <div class="empty-title">${t("empty.title")}</div>
      <div class="secondary empty-body">${t("empty.body")}</div>
      ${renderButton({
        label: t("fab.create"),
        appearance: "accent",
        onClick: () => {
          this._dialog = { kind: "create" };
        },
      })}
    </div>`;
  }

  private _renderErrorCard() {
    const t = this._localize;
    const content = html`<div class="error-card">
      ${renderSvgIcon(mdiAlertCircleOutline, { class: "error-icon" })}
      <div class="empty-title">${t("error.load")}</div>
      <div class="secondary">${this._error}</div>
      ${renderButton({
        label: t("action.retry"),
        appearance: "filled",
        onClick: () => {
          this._error = undefined;
          void this._fetch();
        },
      })}
    </div>`;
    return isDefined("ha-card")
      ? html`<ha-card class="error-wrap">${content}</ha-card>`
      : html`<div class="card error-wrap">${content}</div>`;
  }

  private _renderDialog(roles: LogicalDeviceInfo[]) {
    const dialog = this._dialog;
    if (!dialog) {
      return nothing;
    }
    const t = this._localize;
    const close = () => {
      this._dialog = undefined;
    };
    switch (dialog.kind) {
      case "create":
        return html`<ld-create-dialog
          .hass=${this.hass}
          .localize=${t}
          .entryId=${this._list?.entry_id}
          @created=${this._created}
          @refetch=${() => this._scheduleRefetch()}
          @ld-dialog-closed=${close}
        ></ld-create-dialog>`;
      case "edit":
        return html`<ld-edit-dialog
          .hass=${this.hass}
          .localize=${t}
          .deviceId=${dialog.deviceId}
          @refetch=${() => this._scheduleRefetch()}
          @ld-dialog-closed=${close}
        ></ld-edit-dialog>`;
      case "entity-source":
        return html`<ld-entity-source-dialog
          .hass=${this.hass}
          .localize=${t}
          .roleId=${dialog.roleId}
          .proxyId=${dialog.proxyId}
          .roles=${roles}
          @bound=${(ev: CustomEvent<{ roleId: string }>) =>
            this._markPending(ev.detail.roleId)}
          @refetch=${() => this._scheduleRefetch()}
          @ld-dialog-closed=${close}
        ></ld-entity-source-dialog>`;
      case "add-entity":
        return html`<ld-add-entity-dialog
          .hass=${this.hass}
          .localize=${t}
          .roleId=${dialog.roleId}
          .roles=${roles}
          @added=${this._entityAdded}
          @refetch=${() => this._scheduleRefetch()}
          @ld-dialog-closed=${close}
        ></ld-add-entity-dialog>`;
      case "connect":
        return html`<ld-connect-dialog
          .hass=${this.hass}
          .localize=${t}
          .entryId=${this._list?.entry_id}
          .roleId=${dialog.roleId}
          .roles=${roles}
          .initialDeviceId=${dialog.deviceId}
          @bound=${(ev: CustomEvent<{ roleId: string }>) =>
            this._markPending(ev.detail.roleId)}
          @refetch=${() => this._scheduleRefetch()}
          @ld-dialog-closed=${close}
        ></ld-connect-dialog>`;
      default:
        return html`<ld-confirm-dialog
          .hass=${this.hass}
          .localize=${t}
          .params=${dialog.params}
          @refetch=${() => this._scheduleRefetch()}
          @ld-dialog-closed=${close}
        ></ld-confirm-dialog>`;
    }
  }

  // --- menus and actions ---------------------------------------------------------

  private _topMenuItems(
    view: View,
    roles: LogicalDeviceInfo[],
    detailsRole: LogicalDeviceInfo | undefined,
  ): MenuItem[] {
    const t = this._localize;
    if (view.kind === "details") {
      return [
        {
          id: "edit",
          label: t("action.edit"),
          iconPath: mdiPencil,
          disabled: !detailsRole?.device_id,
        },
        {
          id: "device-page",
          label: t("action.open_device_page"),
          iconPath: mdiOpenInNew,
          disabled: !detailsRole?.device_id,
        },
        { id: "divider", label: "", divider: true },
        { id: "delete", label: t("action.delete"), iconPath: mdiDelete, danger: true },
      ];
    }
    const connected = roles.filter((role) => boundProxies(role).length > 0);
    return [
      {
        id: "disconnect-all",
        label: t("menu.disconnect_all", { count: connected.length }),
        iconPath: mdiLinkVariantOff,
        disabled: connected.length === 0,
      },
      { id: "reload", label: t("menu.reload"), iconPath: mdiRefresh },
      {
        id: "open-integration",
        label: t("menu.open_integration"),
        iconPath: mdiPuzzleOutline,
      },
    ];
  }

  private _topMenuAction(id: string, detailsRole: LogicalDeviceInfo | undefined) {
    switch (id) {
      case "reload":
        void this._fetch();
        break;
      case "open-integration":
        navigate("/config/integrations/integration/logical_devices");
        break;
      case "disconnect-all":
        this._confirmDisconnectAll();
        break;
      case "edit":
        if (detailsRole?.device_id) {
          this._dialog = { kind: "edit", deviceId: detailsRole.device_id };
        }
        break;
      case "device-page":
        if (detailsRole?.device_id) {
          navigate(`/config/devices/device/${detailsRole.device_id}`);
        }
        break;
      case "delete":
        if (detailsRole) {
          this._confirmDelete(detailsRole);
        }
        break;
    }
  }

  private _handleAction = (
    ev: CustomEvent<RoleActionDetail & { deviceId?: string }>,
  ) => {
    const { action, roleId, deviceId } = ev.detail;
    const role = this._list?.logical_devices.find((item) => item.id === roleId);
    if (!role) {
      return;
    }
    switch (action) {
      case "details":
        this._goTo(`${PANEL_PATH}/device/${roleId}`);
        break;
      case "edit":
        if (role.device_id) {
          this._dialog = { kind: "edit", deviceId: role.device_id };
        }
        break;
      case "connect":
      case "change-source-device":
        this._dialog = { kind: "connect", roleId };
        break;
      case "disconnect":
        this._confirmDisconnect(role);
        break;
      case "device-page":
        if (role.device_id) {
          navigate(`/config/devices/device/${role.device_id}`);
        }
        break;
      case "delete":
        this._confirmDelete(role);
        break;
      default:
        if ((action as string) === "source-device-page" && deviceId) {
          navigate(`/config/devices/device/${deviceId}`);
        }
    }
  };

  private _handleSourceAction = (ev: CustomEvent<SourceActionDetail>) => {
    const detail = ev.detail;
    if (detail.action === "create") {
      this._dialog = { kind: "create" };
    } else {
      // The logical device is chosen in the dialog.
      this._dialog = { kind: "connect", deviceId: detail.deviceId };
    }
  };

  private _handleEntityAction = (ev: CustomEvent<EntityActionDetail>) => {
    const { action, roleId, proxyId } = ev.detail;
    const role = this._list?.logical_devices.find((item) => item.id === roleId);
    if (!role) {
      return;
    }
    if (action === "add") {
      this._dialog = { kind: "add-entity", roleId };
      return;
    }
    const proxy = role.proxies.find((item) => item.id === proxyId);
    if (!proxy) {
      return;
    }
    switch (action) {
      case "change-source":
      case "connect":
        this._dialog = { kind: "entity-source", roleId, proxyId: proxy.id };
        break;
      case "disconnect":
        void this._disconnectEntity(role, proxy);
        break;
      case "remove":
        this._confirmRemoveEntity(role, proxy);
        break;
    }
  };

  /** Disconnecting one entity is reversible: no confirmation. */
  private async _disconnectEntity(role: LogicalDeviceInfo, proxy: ProxyInfo) {
    try {
      await unbindProxy(this.hass, proxy.id);
      this._markPending(role.id);
    } catch (error) {
      const t = this._localize;
      if (isWsError(error) && error.code === "not_found") {
        showToast(this, t("error.not_found"));
        this._scheduleRefetch();
      } else {
        showToast(
          this,
          t("error.generic", {
            message: isWsError(error) ? error.message : String(error),
          }),
        );
      }
    }
  }

  private _confirmRemoveEntity(role: LogicalDeviceInfo, proxy: ProxyInfo) {
    const t = this._localize;
    const source = proxySource(this.hass, proxy);
    this._dialog = {
      kind: "confirm",
      params: {
        title: t("remove_entity.title", {
          name: proxyDisplayName(this.hass, role, proxy),
        }),
        body: t("remove_entity.body", {
          source: [source.device, source.entity].filter(Boolean).join(" "),
        }),
        actionLabel: t("action.remove"),
        danger: true,
        action: async () => {
          await deleteProxy(this.hass, proxy.id);
          this._markPending(role.id);
        },
      },
    };
  }

  private _confirmDisconnect(role: LogicalDeviceInfo) {
    const t = this._localize;
    const device = sourceDeviceIds(role)
      .map((id) => deviceName(this.hass, id, t("device.unknown")))
      .join(", ");
    this._dialog = {
      kind: "confirm",
      params: {
        title: t("disconnect.title", { name: roleName(this.hass, role, t), device }),
        body: t("disconnect.body", { count: role.proxies.length }),
        actionLabel: t("action.disconnect"),
        action: async () => {
          await unbindDevice(this.hass, role.id);
          this._markPending(role.id);
        },
      },
    };
  }

  private _confirmDisconnectAll() {
    const t = this._localize;
    const connected = this._sortedRoles().filter(
      (role) => boundProxies(role).length > 0,
    );
    if (!connected.length) {
      return;
    }
    const names = connected.map((role) => roleName(this.hass, role, t)).join(", ");
    this._dialog = {
      kind: "confirm",
      params: {
        title: t("disconnect_all.title"),
        body:
          connected.length === 1
            ? t("disconnect_all.body_one", { names })
            : t("disconnect_all.body", { count: connected.length, names }),
        actionLabel: t("action.disconnect_all"),
        action: (progress) => this._disconnectAll(connected, progress),
      },
    };
  }

  /**
   * Disconnects the roles one after the other. Each unbind schedules a reload
   * of the config entry, during which the commands answer not_found: the next
   * one waits for the update that ends it. The first error stops the run; what
   * was disconnected until then stays so.
   */
  private async _disconnectAll(
    roles: LogicalDeviceInfo[],
    progress: (text: string) => void,
  ) {
    const t = this._localize;
    let done = 0;
    try {
      for (const role of roles) {
        progress(
          t("disconnect_all.progress", { done: done + 1, total: roles.length }),
        );
        await unbindDevice(this.hass, role.id);
        this._markPending(role.id);
        done++;
        if (done < roles.length) {
          await this._nextUpdate();
        }
      }
      showToast(
        this,
        done === 1
          ? t("disconnect_all.done_one")
          : t("disconnect_all.done", { count: done }),
      );
    } catch (error) {
      showToast(
        this,
        t("disconnect_all.partial", {
          done,
          total: roles.length,
          error: isWsError(error) ? error.message : String(error),
        }),
      );
      this._scheduleRefetch();
    }
  }

  private _confirmDelete(role: LogicalDeviceInfo) {
    const t = this._localize;
    this._dialog = {
      kind: "confirm",
      params: {
        title: t("delete.title", { name: roleName(this.hass, role, t) }),
        body: t("delete.body", { count: role.proxies.length }),
        actionLabel: t("action.delete"),
        danger: true,
        action: async () => {
          await deleteDevice(this.hass, role.id);
          // The deletion is final: drop the role instead of showing it
          // nameless until the reload is done.
          if (this._list) {
            this._list = {
              ...this._list,
              logical_devices: this._list.logical_devices.filter(
                (item) => item.id !== role.id,
              ),
            };
          }
          if (this._view.kind === "details") {
            navigate(PANEL_PATH, true);
          }
          this._scheduleRefetch();
        },
      },
    };
  }

  private _entityAdded = (ev: CustomEvent<AddedDetail>) => {
    const { roleId, autoName } = ev.detail;
    this._markPending(roleId);
    if (autoName) {
      // Named once the reload has given the new entity its registry entry.
      this._queueRename(roleId, autoName);
      this._scheduleRefetch();
    }
  };

  private _created = async (ev: CustomEvent<CreatedDetail>) => {
    const { logical_device_id, autoName } = ev.detail;
    this._markPending(logical_device_id);
    if (autoName) {
      this._queueRename(logical_device_id, autoName);
    }
    await this._fetch();
    this._goTo(`${PANEL_PATH}/device/${logical_device_id}`);
  };

  static styles = [
    ...fallbackStyles,
    css`
      :host {
        display: block;
        height: 100%;
        background: var(--primary-background-color);
      }
      .tabs {
        display: flex;
        padding: 0 4px;
      }
      ha-tab-group {
        --ha-tab-track-color: transparent;
      }
      ha-tab-group-tab {
        font-size: var(--ha-font-size-m, 14px);
      }
      ha-tab-group-tab::part(base) {
        height: 48px;
        padding-top: 0;
        padding-bottom: 0;
        display: flex;
        align-items: center;
      }
      .tablist {
        display: flex;
        height: 48px;
      }
      .tab {
        height: 48px;
        padding: 0 16px;
        border: none;
        border-bottom: 2px solid transparent;
        background: transparent;
        color: var(--secondary-text-color);
        font: inherit;
        font-weight: var(--ha-font-weight-medium, 500);
        cursor: pointer;
      }
      .tab.active {
        color: var(--primary-color);
        border-bottom-color: var(--primary-color);
      }
      .content {
        padding-top: 8px;
        min-height: 100%;
      }
      .frame {
        display: flex;
        flex-direction: column;
        height: 100%;
      }
      .bar {
        position: sticky;
        top: 0;
        z-index: 4;
        background: var(--app-header-background-color, var(--primary-background-color));
        color: var(--app-header-text-color, var(--primary-text-color));
        border-bottom: var(--app-header-border-bottom, 1px solid var(--divider-color));
      }
      .bar-row {
        display: flex;
        align-items: center;
        gap: 4px;
        height: var(--header-height, 56px);
        padding: 0 12px;
      }
      .bar-title {
        flex: 1 1 auto;
        font-size: var(--ha-font-size-xl, 20px);
        padding-inline-start: 12px;
      }
      .scroll {
        flex: 1 1 auto;
        overflow: auto;
      }
      .loading {
        display: flex;
        justify-content: center;
        padding: 64px 0;
        animation: ld-appear 0s 300ms both;
      }
      @keyframes ld-appear {
        from {
          opacity: 0;
        }
        to {
          opacity: 1;
        }
      }
      .empty,
      .error-card {
        display: flex;
        flex-direction: column;
        align-items: center;
        text-align: center;
        gap: 12px;
        padding: 64px 16px;
      }
      .error-wrap {
        margin: 16px;
      }
      .empty-icon,
      .error-icon {
        --mdc-icon-size: 64px;
        width: 64px;
        height: 64px;
        color: var(--secondary-text-color);
      }
      .error-icon {
        color: var(--error-color);
      }
      .empty-title {
        font-size: var(--ha-font-size-xl, 20px);
      }
      .empty-body {
        max-width: 420px;
        font-size: var(--ha-font-size-m, 14px);
      }
      .fab-space {
        height: calc(80px + var(--safe-area-inset-bottom, 0px));
      }
      .fab {
        position: fixed;
        right: calc(16px + var(--safe-area-inset-right, 0px));
        bottom: calc(16px + var(--safe-area-inset-bottom, 0px));
        z-index: 1;
        --ha-button-box-shadow: var(
          --ha-box-shadow-l,
          0 8px 10px 1px rgba(0, 0, 0, 0.14),
          0 3px 14px 2px rgba(0, 0, 0, 0.12),
          0 5px 5px -3px rgba(0, 0, 0, 0.2)
        );
        box-shadow: var(--ha-button-box-shadow);
        border-radius: 16px;
        --ha-button-border-radius: 16px;
      }
      :host(:not([narrow])) .fab {
        right: 24px;
        bottom: 24px;
      }
    `,
  ];
}
