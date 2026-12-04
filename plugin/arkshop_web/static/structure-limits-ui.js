/* Structure Limits: real configuration controls, with activation shown separately. */
(() => {
  "use strict";
  const state = {servers: [], server: null, policy: null, loading: null, loaded: false, dirty: false, policyDirty: false, offset: 0, structures: []};
  const $ = id => document.getElementById(id);
  const escape = value => String(value ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"})[c]);
  const number = value => Number(value || 0).toLocaleString("pt-BR");
  const api = async (path, options = {}) => {
    const response = await fetch((typeof API === "string" ? API : "") + path, {credentials: "same-origin", cache: "no-store", ...options});
    const body = await response.json().catch(() => ({}));
    if (!response.ok || !body.ok) {const error = new Error(body.error || "Não foi possível concluir a operação."); error.status = response.status; throw error;}
    return body;
  };
  const feedback = (id, text, error = false) => { const el = $(id); if (el) {el.textContent = text; el.classList.toggle("is-error", error);} };
  const isAdmin = () => typeof _auth !== "undefined" && Boolean(_auth?.is_admin);
  function renderPolicy(policy) {
    if (state.policy?.actor_steam_id !== policy.actor_steam_id) licenseRequest = null;
    state.policy = policy;
    if (!licenseRequest && !licensePurchasePending) {
      try {licenseRequest = JSON.parse(sessionStorage.getItem(licensePendingKey()) || "null");}
      catch (_) {licenseRequest = null;}
    }
    $("sl-license-price").textContent = policy.price > 0 ? `${number(policy.price)} Âmbares` : "Preço ainda não definido";
    $("sl-license-reason").textContent = policy.unavailable_reason || "Extras em homologação.";
    let pending = $("sl-license-blockers");
    if (!pending) {
      pending = document.createElement("details"); pending.id = "sl-license-blockers";
      const summary = document.createElement("summary"); summary.textContent = "Situação da contratação e implantação";
      pending.append(summary, document.createElement("ul"));
      $("sl-license-reason").after(pending);
    }
    const list = pending.querySelector("ul"); list.replaceChildren();
    for (const item of [...(policy.blockers || []), ...(policy.deployment_pending || [])]) {
      const row = document.createElement("li"); row.textContent = (item.server_label ? `${item.server_label}: ` : "") + item.message; list.append(row);
    }
    pending.hidden = !(policy.blockers || []).length && !(policy.deployment_pending || []).length;
    const badge = $("sl-license-badge"); if (badge) badge.textContent = policy.sale_available ? "Licença global · 5 mapas" : "Contratação indisponível";
    $("sl-license-buy").disabled = licensePurchasePending || (!licenseRequest && !policy.sale_available);
    $("sl-license-buy").textContent = licenseRequest ? "Consultar contratação pendente" : policy.sale_available ? "Contratar / renovar por 30 dias" : "Contratação indisponível";
    if (isAdmin() && !state.policyDirty) {
      $("sl-policy-price").value = String(policy.price || 0);
      $("sl-policy-enabled").checked = Boolean(policy.enabled);
    }
  }
  window.renderStructureLicenseState = license => {
    const status = $("sl-license-status"); if (!status) return;
    status.textContent = license ? (license.active ? "Licença global ativa · 5 mapas" : "Sem licença ativa") : "Status indisponível";
    let sync = $("sl-license-sync");
    if (!sync) {sync = document.createElement("small"); sync.id = "sl-license-sync"; status.after(sync);}
    const targets = license?.activation_maps || [];
    const confirmed = targets.filter(map => map.state === "confirmed").length;
    sync.textContent = license?.active && targets.length ? `Uma licença compartilhada. Sincronização confirmada em ${confirmed}/${targets.length} mapas${confirmed < targets.length ? "; os demais seguem em implantação, sem nova compra" : ""}.` : "";
    $("sl-license-expiry").textContent = license?.valid_until ? `Válida até ${new Date(license.valid_until).toLocaleString("pt-BR")}` : "";
  };
  let licenseRequest = null, licensePurchasePending = false;
  function licensePendingKey() {return `arkland:structure-license:pending:${state.policy?.actor_steam_id || ""}`;}
  function saveLicenseRequest(value) {
    if (value) sessionStorage.setItem(licensePendingKey(), JSON.stringify(value));
    else sessionStorage.removeItem(licensePendingKey());
    licenseRequest = value;
  }
  async function purchaseStructureLicense() {
    if (licenseRequest && licenseRequest.actor_steam_id !== state.policy?.actor_steam_id) licenseRequest = null;
    if (licensePurchasePending || (!licenseRequest && !state.policy?.sale_available)) return;
    if (!licenseRequest && !window.confirm(`Contratar ou renovar a licença por 30 dias por ${number(state.policy.price)} Âmbares? O prazo restante será somado.`)) return;
    try {if (!licenseRequest) saveLicenseRequest({request_id: crypto.randomUUID(), expected_revision: state.policy.revision, actor_steam_id: state.policy.actor_steam_id});}
    catch (_) {$("sl-license-reason").textContent = "Não foi possível guardar o identificador da contratação nesta aba. Habilite o armazenamento do navegador antes de contratar."; return;}
    licensePurchasePending = true;
    $("sl-license-buy").disabled = true;
    try {
      const result = await api("/api/player/structure-limits/license", {method:"POST", headers:{"Content-Type":"application/json"}, body:JSON.stringify(licenseRequest)});
      saveLicenseRequest(null);
      $("sl-license-reason").textContent = result.message;
      await window.loadStructureLimitsControls(true);
      if (typeof window.loadStructureLimits === "function") await window.loadStructureLimits(true);
    } catch (error) {
      // Keep the same request after an uncertain outcome; retry cannot debit twice.
      if (error.status >= 400 && error.status < 500) saveLicenseRequest(null);
      $("sl-license-reason").textContent = error.message + (licenseRequest ? " Ao tentar novamente, será consultada a mesma contratação." : "");
    } finally {
      licensePurchasePending = false;
      $("sl-license-buy").disabled = !licenseRequest && !state.policy?.sale_available;
      $("sl-license-buy").textContent = licenseRequest ? "Consultar contratação pendente" : state.policy?.sale_available ? "Contratar / renovar por 30 dias" : "Contratação indisponível";
    }
  }
  window.loadStructureLimitsControls = async force => {
    if (!$("sl-admin-card") || typeof _auth === "undefined" || !_auth.authenticated) return;
    $("sl-admin-card").classList.toggle("hidden", !isAdmin());
    if (state.loading) return state.loading;
    if (state.loaded && (!force || state.dirty || state.policyDirty)) return;
    state.loading = (async () => {
      try {
        const result = await api(isAdmin() ? "/api/admin/structure-limits/config" : "/api/player/structure-limits/policy");
        renderPolicy(result.license_policy);
        if (isAdmin()) {
          const selected = state.server?.server_id;
          state.servers = result.servers || [];
          $("sl-server").innerHTML = state.servers.length ? state.servers.map(s => `<option value="${escape(s.server_id)}">${escape(s.label)}${s.plugin_installed ? "" : " · plugin indisponível"}</option>`).join("") : '<option value="">Nenhum servidor registrado</option>';
          selectServer(state.servers.find(s => s.server_id === selected)?.server_id || state.servers[0]?.server_id);
        }
        state.loaded = true;
      } catch (error) {
        $("sl-license-price").textContent = "Indisponível";
        feedback("sl-config-feedback", error.message, true);
        $("sl-license-reason").textContent = "Não foi possível consultar a configuração agora.";
      } finally {state.loading = null;}
    })();
    return state.loading;
  };
  function selectServer(id) {
    state.server = state.servers.find(s => s.server_id === id) || null;
    state.dirty = false; state.offset = 0;
    const server = state.server;
    $("sl-server").value = server?.server_id || "";
    $("sl-config-save").disabled = !server;
    $("sl-plugin-reload").disabled = !server?.reload_available;
    $("sl-global").value = String(server?.config?.LPG ?? "");
    $("sl-percent").value = String(server?.config?.ExtraPercentage ?? 25);
    $("sl-save-native").checked = false;
    $("sl-save-native").disabled = !server?.plugin_installed;
    $("sl-specific-rows").replaceChildren();
    (server?.config?.SpecificBlueprints || []).forEach(row => addRow(row, false));
    updateExtras();
    $("sl-server-state").textContent = !server ? "Cadastre os servidores antes de configurar limites." :
      `${server.plugin_installed ? "Plugin encontrado" : "Plugin não encontrado neste host"} · ${server.runtime?.enforcement === true ? "Bloqueio geral ativo" : server.runtime?.enforcement === false ? "Bloqueio geral desligado" : "Estado atual do jogo indisponível"}. ` +
      (server.applied_confirmed ? "Configuração aplicada confirmada." : server.saved_at ? `Configuração salva em ${new Date(server.saved_at).toLocaleString("pt-BR")}; aplicação no jogo ainda não confirmada.` : "Exibindo a configuração disponível em arquivo; aplicação no jogo ainda não confirmada.");
    feedback("sl-config-feedback", "");
    loadStructures();
  }
  function addRow(value = {}, dirty = true) {
    const row = document.createElement("div"); row.className = "sl-specific-row";
    row.innerHTML = `<label>Nome da estrutura<input data-sl-name value="${escape(value.Name || "")}" maxlength="120" placeholder="Nome para exibição"></label><label>Blueprint de ator<input data-sl-blueprint value="${escape(value.Blueprint || "")}" maxlength="512" placeholder="/Game/.../Estrutura.Estrutura"></label><label>LEG · primário<input data-sl-leg type="number" min="1" max="1000000000" step="1" value="${escape(value.LEG || 1)}"></label><label>LEE · vagas extras<input data-sl-lee type="number" min="0" max="1000000000" step="1" value="${escape(value.LEE ?? "")}" aria-label="LEE personalizado; vazio usa o percentual automático"><small data-sl-lee-hint></small></label><button type="button" class="btn btn-ghost btn-sm" aria-label="Remover limite desta estrutura">Remover</button>`;
    row.querySelector("button").addEventListener("click", () => {row.remove(); state.dirty = true;});
    row.addEventListener("input", () => {state.dirty = true; updateExtras();});
    $("sl-specific-rows").append(row);
    if (dirty) state.dirty = true;
    updateExtras();
  }
  function readSpecificRow(row) {
    const entry = {Name: row.querySelector("[data-sl-name]").value, Blueprint: row.querySelector("[data-sl-blueprint]").value, LEG: Number(row.querySelector("[data-sl-leg]").value)};
    const rawExtra = row.querySelector("[data-sl-lee]").value.trim();
    if (rawExtra !== "") {
      const extra = Number(rawExtra);
      if (!Number.isSafeInteger(extra) || extra < 0 || extra > 1000000000)
        throw new Error("LEE deve ser uma quantidade inteira de vagas extras entre 0 e 1000000000.");
      entry.LEE = extra;
    }
    return entry;
  }
  function updateExtras() {
    const primary = Number($("sl-global").value), percentage = Number($("sl-percent").value);
    const valid = Number.isSafeInteger(primary) && primary >= 0 && Number.isSafeInteger(percentage) && percentage >= 0 && percentage <= 100;
    $("sl-lpe-preview").textContent = valid ? number(Math.ceil(primary * percentage / 100)) : "—";
    $("sl-max-preview").textContent = valid ? number(primary + Math.ceil(primary * percentage / 100)) : "—";
    document.querySelectorAll(".sl-specific-row").forEach(row => {
      const value = Number(row.querySelector("[data-sl-leg]").value);
      const input = row.querySelector("[data-sl-lee]");
      const automatic = valid && Number.isSafeInteger(value) && value > 0 ? Math.ceil(value * percentage / 100) : null;
      input.placeholder = automatic === null ? "Automático" : `Auto: ${number(automatic)}`;
      const extra = input.value.trim() === "" ? automatic : Number(input.value);
      row.querySelector("[data-sl-lee-hint]").textContent = Number.isSafeInteger(extra) && extra >= 0 && Number.isSafeInteger(value) && value > 0
        ? `${input.value.trim() === "" ? "Automático" : "Personalizado"}: ${number(extra)} · total com licença: ${number(value + extra)}. Vazio = automático.`
        : "Informe vagas extras inteiras ou deixe vazio para automático.";
    });
  }
  async function savePolicy() {
    const button = $("sl-policy-save"); button.disabled = true;
    try {
      const result = await api("/api/admin/structure-limits/license-policy", {method: "PUT", headers: {"Content-Type": "application/json"}, body: JSON.stringify({price: Number($("sl-policy-price").value), enabled: $("sl-policy-enabled").checked, expected_revision: state.policy?.revision})});
      state.policyDirty = false; renderPolicy(result.license_policy); feedback("sl-policy-feedback", result.message);
    } catch (error) {feedback("sl-policy-feedback", error.message, true);} finally {button.disabled = false;}
  }
  async function saveConfig() {
    const server = state.server; if (!server) return;
    const button = $("sl-config-save"); button.disabled = true;
    try {
      const config = {LPG: Number($("sl-global").value), ExtraPercentage: Number($("sl-percent").value), SpecificBlueprints: Array.from(document.querySelectorAll(".sl-specific-row"), readSpecificRow)};
      const result = await api(`/api/admin/structure-limits/config/${encodeURIComponent(server.server_id)}`, {method: "PUT", headers: {"Content-Type": "application/json"}, body: JSON.stringify({config, expected_revision: server.revision, expected_file_revision: server.file_revision, save_plugin_file: $("sl-save-native").checked})});
      state.servers = state.servers.map(s => s.server_id === server.server_id ? result.server : s);
      selectServer(server.server_id); feedback("sl-config-feedback", result.message);
    } catch (error) {feedback("sl-config-feedback", error.message, true);} finally {button.disabled = false;}
  }
  function structureTeleportCommand(confirmation) {
    if (confirmation?.verified !== true || !Number.isFinite(confirmation.checked_at_unix) || Date.now() / 1000 - confirmation.checked_at_unix < 0 || Date.now() / 1000 - confirmation.checked_at_unix > 10) return "";
    const position = confirmation.position;
    const values = [position?.x, position?.y, position?.z];
    if (values.length !== 3 || !values.every(value => typeof value === "number" && Number.isFinite(value))) return "";
    return `cheat SetPlayerPos ${values.map(value => value.toFixed(3)).join(" ")}`;
  }
  async function copyStructureTeleport(button) {
    const row = state.structures[Number(button.dataset.slTeleport)];
    const serverId = state.server?.server_id;
    if (!row || !serverId || !state.server.teleport_available) return;
    const serverLabel = state.server?.label || state.server?.server_id || "selecionado";
    button.disabled = true;
    feedback("sl-structure-info", "Consultando no jogo um ponto próximo com piso e espaço livre…");
    let command = "";
    try {
      const result = await api(`/api/admin/structure-limits/teleport-spot/${encodeURIComponent(serverId)}/${encodeURIComponent(row.structure_id)}`, {method: "POST"});
      if (state.server?.server_id !== serverId) return;
      command = structureTeleportCommand(result);
      if (!command) throw new Error("A confirmação do destino expirou ou é inválida. Consulte novamente.");
      try {await navigator.clipboard.writeText(command);}
      catch (error) {
        if (typeof _fallbackCopyText !== "function" || !_fallbackCopyText(command)) throw error;
      }
      feedback("sl-structure-info", `Destino livre verificado e copiado para ${serverLabel}. Use imediatamente, a pé; o local pode mudar: ${command}`);
    } catch (error) {
      feedback("sl-structure-info", command ? `Destino verificado, mas a cópia falhou. Consulte novamente para obter um comando atualizado.` : error.message, true);
    } finally {
      button.disabled = !state.server?.teleport_available;
    }
  }
  async function loadStructures() {
    const server = state.server; if (!server) {$("sl-structure-results").textContent = "Selecione um servidor."; return;}
    const selected = server.server_id;
    try {
      const params = new URLSearchParams({server_id: selected, offset: String(state.offset), q: $("sl-structure-search").value, steam_id: $("sl-structure-steam").value.trim()});
      $("sl-structure-info").textContent = "Consultando inventário…";
      const result = await api(`/api/admin/structure-limits/structures?${params}`);
      if (state.server?.server_id !== selected) return;
      state.structures = result.items || [];
      $("sl-structure-prev").disabled = state.offset === 0;
      $("sl-structure-next").disabled = state.offset + 100 >= Number(result.total || 0);
      $("sl-structure-info").textContent = !result.available ? "Inventário indisponível neste servidor." : `${number(result.total)} estrutura(s) encontrada(s). ${result.scope_note || ""}`;
      if (result.membership?.tribe_id) {
        const membership = result.membership;
        $("sl-structure-info").textContent = `Tribo: ${membership.tribe_name || "Nome indisponível"} (ID ${membership.tribe_id}) · ${number(result.total)} estrutura(s). ` +
          (membership.source === "native_connected" ? "Vínculo conferido com o jogador conectado." : `${membership.source === "ase_profile_and_tribe" ? "Perfil e membros da tribo conferidos no save" : "Último vínculo sincronizado"}${membership.seen_at ? ` em ${membership.seen_at}` : ""}.`);
      } else if (result.available && $("sl-structure-steam").value.trim() && !result.total) {
        $("sl-structure-info").textContent += ` Neste servidor há ${number(result.server_total)} estruturas; ${number(result.tribal_without_individual)} estão vinculadas à tribo, sem SteamID individual.`;
      }
      $("sl-structure-results").innerHTML = state.structures.length ? `<div class="sl-table-wrap"><table class="sl-table"><thead><tr><th>ID</th><th>Estrutura / blueprint</th><th>Tribo</th><th>SteamID registrado</th><th>Ações</th></tr></thead><tbody>${state.structures.map((r, i) => `<tr><td>${escape(r.structure_id)}</td><td>${escape(r.actor_name || "Estrutura")}<small>${escape(r.blueprint)}</small></td><td>${escape(r.tribe_name || "Nome indisponível")}<small>ID ${escape(r.tribe_id || "—")}</small></td><td>${escape(r.steam_id || "Propriedade da tribo")}</td><td><div class="sl-structure-actions"><button type="button" class="btn btn-ghost btn-sm" data-sl-use="${i}">Definir LEG</button><button type="button" class="btn btn-ghost btn-sm" data-sl-teleport="${i}" title="${server.teleport_available ? "Verificar piso e espaço para seu personagem conectado neste mapa" : "Este mapa ainda não dispõe da verificação de destino livre; a posição bruta não será copiada"}" ${server.teleport_available ? "" : "disabled"}>Verificar e copiar teleporte</button></div></td></tr>`).join("")}</tbody></table></div>` : "Nenhuma estrutura corresponde aos filtros.";
      $("sl-structure-results").querySelectorAll("[data-sl-teleport]").forEach(button => button.addEventListener("click", () => copyStructureTeleport(button)));
      document.querySelectorAll("[data-sl-use]").forEach(button => button.addEventListener("click", () => {
        const item = state.structures[Number(button.dataset.slUse)];
        const existing = Array.from(document.querySelectorAll("[data-sl-blueprint]")).find(input => input.value.toLowerCase() === String(item.blueprint).toLowerCase());
        if (existing) {existing.focus(); return;}
        addRow({Name: item.actor_name || "", Blueprint: item.blueprint, LEG: 1});
        $("sl-specific-rows").scrollIntoView({behavior: "smooth", block: "center"});
      }));
    } catch (error) {if (state.server?.server_id === selected) {$("sl-structure-info").textContent = error.message; $("sl-structure-results").replaceChildren();}}
  }
  function bind() {
    $("sl-license-buy")?.addEventListener("click", purchaseStructureLicense);
    if (!$("sl-policy-save")) return;
    $("sl-policy-save").addEventListener("click", savePolicy);
    ["sl-policy-price", "sl-policy-enabled"].forEach(id => $(id).addEventListener("input", () => {state.policyDirty = true;}));
    $("sl-config-save").addEventListener("click", saveConfig);
    $("sl-plugin-reload").addEventListener("click", async () => {
      const server = state.server; if (!server) return;
      if (state.dirty) {feedback("sl-reload-feedback", "Salve ou descarte as alterações antes de recarregar.", true); return;}
      const button = $("sl-plugin-reload"); button.disabled = true;
      feedback("sl-reload-feedback", "Executando StructureLimits.Reload e aguardando a confirmação da configuração…");
      try {
        const result = await api(`/api/admin/structure-limits/reload/${encodeURIComponent(server.server_id)}`, {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify({expected_run_id: server.run_id, expected_file_revision: server.file_revision})});
        feedback("sl-reload-feedback", result.message);
        state.loaded = false; await window.loadStructureLimitsControls(true);
      } catch (error) {feedback("sl-reload-feedback", error.message, true);} finally {button.disabled = !state.server?.reload_available;}
    });
    $("sl-structure-clear-steam").addEventListener("click", () => {$("sl-structure-steam").value = ""; state.offset = 0; loadStructures();});
    $("sl-specific-add").addEventListener("click", () => addRow());
    $("sl-config-discard").addEventListener("click", () => {state.dirty = false; state.loaded = false; window.loadStructureLimitsControls(true);});
    $("sl-server").addEventListener("change", event => {
      if (state.dirty) {event.target.value = state.server?.server_id || ""; feedback("sl-config-feedback", "Salve ou descarte as alterações antes de trocar de servidor.", true); return;}
      selectServer(event.target.value);
    });
    ["sl-global", "sl-percent", "sl-save-native"].forEach(id => $(id).addEventListener("input", () => {state.dirty = true; updateExtras();}));
    $("sl-structure-refresh").addEventListener("click", () => {state.offset = 0; loadStructures();});
    ["sl-structure-search", "sl-structure-steam"].forEach(id => $(id).addEventListener("keydown", event => {if (event.key === "Enter") {state.offset = 0; loadStructures();}}));
    $("sl-structure-prev").addEventListener("click", () => {state.offset = Math.max(0, state.offset - 100); loadStructures();});
    $("sl-structure-next").addEventListener("click", () => {state.offset += 100; loadStructures();});
    const panel = document.querySelector('[data-myarea-panel="limits"]');
    if (panel?.classList.contains("is-active")) window.loadStructureLimitsControls(false);
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", bind, {once: true}); else bind();
})();
