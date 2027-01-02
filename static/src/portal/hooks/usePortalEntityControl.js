/** @odoo-module **/

import { useState, onWillUnmount } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";
import { callService as portalCallService, fetchState } from "../portal_entity_service";
import { createActionExecutor, buildActionsFromConfig } from "../../hooks/entity_control";

// Home Assistant confirms the command first; the new state arrives in Odoo a moment later
const REFRESH_AFTER_CONTROL_MS = [300, 1000, 3000];

/**
 * Portal-specific Entity Control Hook
 * Uses callService style, consistent with HA API
 * Authentication via Odoo session cookie (no token needed)
 *
 * API unified with useEntityControl:
 * - state: { entityState, attributes, isLoading, error }
 * - actions: { toggle, turnOn, turnOff, ..., callService }
 * - entityId, domain: metadata
 * - refresh: Portal-specific manual refresh method
 *
 * @param {Object} entityData - Entity initial data { id, domain, entity_state, ... }
 * @param {Object} urls - API endpoint URLs { stateUrl, serviceUrl }
 * @returns {Object} { state, actions, entityId, domain, refresh }
 *   - state: Reactive state with entityState, attributes, isLoading, error
 *   - actions: Domain-specific actions plus generic callService(service, additionalData)
 *   - entityId: HA entity_id string for display
 *   - domain: Entity domain string
 *   - refresh: Async function to manually refresh state from server
 *   - reload: the same without loading indicator and error, for polling
 *   - update: take over { entity_state, attributes } that somebody else has read
 */
export function usePortalEntityControl(entityData, urls = {}) {
    // Use Odoo record ID for API calls, HA entity_id for display
    const odooId = entityData.id;  // Odoo record ID (integer)
    const haEntityId = entityData.entity_id;  // HA entity ID string (e.g., "switch.test_switch")
    const domain = entityData.domain;
    const stateUrl = urls.stateUrl;
    const serviceUrl = urls.serviceUrl;

    const state = useState({
        entityState: entityData.entity_state || "unknown",
        attributes: entityData.attributes || {},
        isLoading: false,
        error: null,
    });

    let timers = [];
    onWillUnmount(() => timers.forEach(clearTimeout));

    // Take over the state from the server, without a loading indicator
    async function reload() {
        try {
            const result = await fetchState(stateUrl);
            if (result.success && result.data) {
                update(result.data);
            }
        } catch (error) {
            console.warn("[Portal] Reading the state failed:", error);
        }
    }

    function update(data) {
        // Also during a command: nobody sends this state again when the command fails
        state.entityState = data.entity_state;
        state.attributes = data.attributes || {};
    }

    // Create service caller using portal service (no token needed)
    const serviceCaller = async (serviceDomain, service, serviceData) => {
        const result = await portalCallService(serviceUrl, serviceDomain, service, serviceData);

        if (result.success) {
            // The answer still contains the state from before the command
            timers.forEach(clearTimeout);
            timers = REFRESH_AFTER_CONTROL_MS.map((delay) => setTimeout(reload, delay));
        } else {
            // Ensure error is a string
            const errorMsg = typeof result.error === 'string'
                ? result.error
                : (result.error?.message || JSON.stringify(result.error) || _t("The service call failed"));
            throw new Error(errorMsg);
        }

        return result;
    };

    // Create action executor (no optimistic updates for portal - wait for server response)
    const executor = createActionExecutor(serviceCaller, state, {
        loadingKey: "isLoading",
    });

    // Build actions using unified buildActionsFromConfig (no optimistic updates for portal)
    const baseActions = buildActionsFromConfig(executor, odooId, domain, {
        enableOptimistic: false,
    });

    // Use baseActions directly (aliases removed in refactoring)
    const actions = { ...baseActions };

    /**
     * Refresh Entity state
     */
    async function refresh() {
        state.isLoading = true;
        state.error = null;

        try {
            const result = await fetchState(stateUrl);
            if (result.success && result.data) {
                state.entityState = result.data.entity_state;
                state.attributes = result.data.attributes || {};
            } else {
                state.error = result.error;
            }
            return result;
        } catch (e) {
            state.error = e.message;
            return { success: false, error: e.message };
        } finally {
            state.isLoading = false;
        }
    }

    /**
     * Generic callService method
     * @param {string} service - e.g., "turn_on", "set_brightness"
     * @param {Object} additionalData - Additional parameters like { brightness: 255 }
     */
    async function callServiceAction(service, additionalData = {}) {
        return executor({
            domain,
            service,
            serviceData: { entity_id: odooId, ...additionalData },
        });
    }

    // Add callService to actions for consistency with useEntityControl
    actions.callService = callServiceAction;

    return {
        state,
        actions,
        entityId: haEntityId,  // Return HA entity ID for display
        domain,
        refresh,
        reload,
        update,
    };
}
