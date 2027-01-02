/** @odoo-module **/

import { onWillUnmount, useEffect, useRef, useState } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";

// How long a control keeps the new value when Home Assistant does not report it
const HOLD_AFTER_SEND_MS = 3500;
// A change that is never sent, e.g. a slider dragged back to where it was
const HOLD_WHILE_EDITING_MS = 30000;

/**
 * The values of sliders and number inputs while the user changes them
 *
 * An update from Home Assistant must neither move a slider that is being dragged
 * nor bring back the old value right after the new one was sent.
 *
 * @param {Object} reports - { name: () => the value in the state of the entity }
 * @returns {Object} { values, input, send }
 *   - values: reactive { name: value }, null where the state of the entity counts
 *   - input(name, value): the user is still changing the value
 *   - send(name, value, action): call action(value) and keep the value until the entity
 *     reports it (HOLD_AFTER_SEND_MS at most, the device may choose another one); falls
 *     back to the state of the entity when the action fails (the action itself reports the error)
 */
export function useControlValues(reports) {
    const names = Object.keys(reports);
    const values = useState(Object.fromEntries(names.map((name) => [name, null])));
    const sent = {};
    const timers = {};
    onWillUnmount(() => Object.values(timers).forEach(clearTimeout));

    useEffect(() => {
        for (const name of names) {
            const isSent = name in sent && values[name] === sent[name];
            if (isSent && Math.abs(reports[name]() - sent[name]) < 1e-6) {
                release(name);
            }
        }
    });

    function release(name) {
        clearTimeout(timers[name]);
        delete sent[name];
        values[name] = null;
    }

    // One timer per control: an earlier one must not end a later change
    function hold(name, value, delay) {
        clearTimeout(timers[name]);
        values[name] = value;
        timers[name] = setTimeout(() => release(name), delay);
    }

    function input(name, value) {
        delete sent[name];
        hold(name, value, HOLD_WHILE_EDITING_MS);
    }

    async function send(name, value, action) {
        hold(name, value, HOLD_WHILE_EDITING_MS);
        sent[name] = value;
        let keep = HOLD_AFTER_SEND_MS;
        try {
            await action(value);
        } catch {
            keep = 0;
        }
        // Unless it was reported already or the user has changed it again
        if (name in sent && values[name] === value) {
            hold(name, value, keep);
        }
    }

    return { values, input, send };
}

/**
 * An input for exact numbers (t-ref with the name of the value), its slider and its buttons
 *
 * The input has no t-att-value: that writes into it after every key, and an unfinished
 * number ("-", "1e") reads as "", so the minus sign would disappear while typing.
 *
 * @param {string} name - of the value in control, and of the t-ref
 * @param {Object} control - from useControlValues
 * @param {Object} options
 * @param {Function} options.getValue - the value to show
 * @param {Function} options.getLimits - { min, max }; other numbers are not sent
 * @param {Function} options.action - called with the number
 * @param {Function} options.showError - called with a message
 * @returns {Object} { input(element), change(element), canStep(), stepHint(), step(direction, size) }
 */
export function useNumberInput(name, control, { getValue, getLimits, action, showError }) {
    const ref = useRef(name);

    function show(element) {
        const text = String(getValue() ?? "");
        if (element.value !== text || element.validity.badInput) {
            element.value = text;
        }
    }

    useEffect(() => {
        const isUnfinished = ref.el?.validity.badInput && ref.el.matches(":focus:enabled");
        if (ref.el && !isUnfinished) {
            show(ref.el);
        }
    });

    function refuse() {
        const [min, max] = [getLimits().min, getLimits().max].map((limit) => (Number.isFinite(limit) ? limit : "\u2026"));
        showError(_t("The value must be between %s and %s.", min, max));
    }

    return {
        input(element) {
            if (!element.validity.badInput) {
                control.input(name, element.value);
            }
        },
        async change(element) {
            const number = parseNumber(element.value);
            if (number !== null && isWithin(number, getLimits())) {
                await control.send(name, number, action);
                return;
            }
            // Nothing is sent: show the current value again
            control.input(name, null);
            show(element);
            if (number !== null) {
                refuse();
            }
        },
        // Without a number there is nothing to add to, e.g. the target temperature of a climate device that is off
        canStep() {
            return parseNumber(getValue()) !== null;
        },
        stepHint() {
            return this.canStep() ? undefined : _t("There is no current value yet: enter a number");
        },
        async step(direction, size) {
            if (!this.canStep()) {
                return;
            }
            const number = stepNumber(getValue(), direction, { ...getLimits(), step: size });
            if (number === null) {
                refuse();
            } else {
                await control.send(name, number, action);
            }
        },
    };
}

/**
 * Home Assistant cannot reach the device. An unknown state is no reason to
 * refuse commands: some devices only have a state after the first one.
 */
export function isUnavailable(state) {
    return state === "unavailable";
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
 * @param {string|number} text
 * @returns {number|null} the exact number; null when it is not a number
 */
export function parseNumber(text) {
    // Number(null) is 0
    const number = String(text ?? "").trim() === "" ? NaN : Number(text);
    return Number.isFinite(number) ? number : null;
}

function isWithin(number, { min, max }) {
    return number >= min && number <= max;
}

/**
 * One step up or down (direction 1 or -1), the last one may be shorter
 * @returns {number|null} null when there is no step: already at the limit, or no number yet
 */
export function stepNumber(current, direction, { min = -Infinity, max = Infinity, step }) {
    const number = parseNumber(current);
    if (number === null) {
        return null;
    }
    const next = Math.min(max, Math.max(min, withoutFloatTail(number + direction * step)));
    return (next - number) * direction > 0 ? next : null;
}
