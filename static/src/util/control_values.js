/** @odoo-module **/

import { onWillUnmount, useState } from "@odoo/owl";

// How long a control keeps the new value until Home Assistant has reported it
const HOLD_AFTER_SEND_MS = 3500;
// A change that is never sent, e.g. a slider dragged back to where it was
const HOLD_WHILE_EDITING_MS = 30000;

/**
 * The values of sliders and number inputs while the user changes them
 *
 * An update from Home Assistant must neither move a slider that is being dragged
 * nor bring back the old value right after the new one was sent.
 *
 * @param {string[]} names
 * @returns {Object} { values, input, send }
 *   - values: reactive { name: value }, null where the state of the entity counts
 *   - input(name, value): the user is still changing the value
 *   - send(name, value, action): keep the value and call action(value); falls back to the
 *     state of the entity when the action fails (the action itself reports the error)
 */
export function useControlValues(names) {
    const values = useState(Object.fromEntries(names.map((name) => [name, null])));
    const timers = {};
    onWillUnmount(() => Object.values(timers).forEach(clearTimeout));

    // One timer per control: an earlier one must not end a later change
    function hold(name, value, delay) {
        clearTimeout(timers[name]);
        values[name] = value;
        timers[name] = setTimeout(() => {
            values[name] = null;
        }, delay);
    }

    async function send(name, value, action) {
        hold(name, value, HOLD_WHILE_EDITING_MS);
        let keep = HOLD_AFTER_SEND_MS;
        try {
            await action(value);
        } catch {
            keep = 0;
        }
        // Unless the user has changed it again in the meantime
        if (values[name] === value) {
            hold(name, value, keep);
        }
    }

    return { values, input: (name, value) => hold(name, value, HOLD_WHILE_EDITING_MS), send };
}

/** 0.1 + 0.2 = 0.3, not 0.30000000000000004 */
function withoutFloatTail(number) {
    return Number(number.toPrecision(12));
}

/** The range of a number entity (Home Assistant defaults where it is missing) */
export function numberRange(attributes) {
    return {
        min: attributes?.min ?? 0,
        max: attributes?.max ?? 100,
        step: attributes?.step || 1,
    };
}

/**
 * @param {string|number} text - what the user entered
 * @param {{min: number, max: number}} range
 * @returns {number|null} the exact number within the range; null when it is not a number
 */
export function parseNumber(text, { min = -Infinity, max = Infinity } = {}) {
    const number = String(text).trim() === "" ? NaN : Number(text);
    return Number.isFinite(number) ? Math.min(max, Math.max(min, number)) : null;
}

/** One step up or down (direction 1 or -1); starts at min when there is no number yet */
export function stepNumber(current, direction, { min = -Infinity, max = Infinity, step }) {
    const number = parseNumber(current);
    if (number === null) {
        return Number.isFinite(min) ? min : null;
    }
    return parseNumber(withoutFloatTail(number + direction * step), { min, max });
}
