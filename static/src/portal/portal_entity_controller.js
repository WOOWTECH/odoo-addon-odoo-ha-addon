/** @odoo-module **/

import { Component, onMounted, onWillUnmount, onWillUpdateProps } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { _t } from "@web/core/l10n/translation";
import { usePortalEntityControl } from "./hooks/usePortalEntityControl";
import { repeatTitle, stateLabel } from "../util/state_label";
import { isUnavailable, numberRange, parseNumber, useControlValues, useNumberInput } from "../util/control_values";

/**
 * PortalEntityController - Entity control component for Portal pages
 *
 * This component provides entity control functionality for Portal (public) pages.
 * It uses the Portal-specific hook which calls the user-authenticated API
 * (session cookie) instead of the old token-based API.
 *
 * Only users with 'control' permission can see and use this component.
 *
 * Mount point pattern (server-rendered):
 *   <div class="o_portal_entity_controller"
 *        data-entity-id="123"
 *        data-entity-domain="light"
 *        data-entity-state="on"
 *        data-entity-name="Living Room Light"
 *        data-entity-ha-id="light.living_room"
 *        data-attributes='{"brightness": 255}'
 *        data-state-url="/my/ha/1/entity/123/state"
 *        data-service-url="/my/ha/1/entity/123/service"
 *        data-permission="control"/>
 */
export class PortalEntityController extends Component {
    static template = "odoo_ha_addon.PortalEntityController";
    static props = {
        entity: { type: Object },
        permission: { type: String, optional: true },
        stateUrl: { type: String, optional: true },
        serviceUrl: { type: String, optional: true },
        poll: { type: Boolean, optional: true }, // No parent that passes on new states
    };

    setup() {
        const urls = {
            stateUrl: this.props.stateUrl,
            serviceUrl: this.props.serviceUrl,
        };

        // Use Portal-specific hook for control logic
        // API matches useEntityControl: { state, actions, entityId, domain, refresh }
        const { state, actions, entityId, domain, refresh, reload, update } = usePortalEntityControl(
            this.props.entity, urls
        );

        this.controlState = state;
        this.actions = actions;
        this.refresh = refresh;
        this.entityId = entityId;
        this.domainValue = domain;

        // The group page reads all entities every 5 seconds: follow what it finds, but do not
        // go back to an older state when it only renders again
        const snapshot = (entity) => JSON.stringify([entity.entity_state, entity.attributes]);
        onWillUpdateProps((nextProps) => {
            if (snapshot(nextProps.entity) !== snapshot(this.props.entity)) {
                update(nextProps.entity);
            }
        });
        if (this.props.poll) {
            let timer;
            onMounted(() => {
                timer = setInterval(() => document.hidden || reload(), 5000);
            });
            onWillUnmount(() => clearInterval(timer));
        }

        // Temporary slider values for immediate visual feedback
        this.control = useControlValues({
            fanPercentage: () => this.attributes?.percentage,
            brightness: () => this.attributes?.brightness,
            colorTemp: () => this.attributes?.color_temp_kelvin,
            coverPosition: () => this.attributes?.current_position,
            coverTiltPosition: () => this.attributes?.current_tilt_position,
            humidity: () => this.attributes?.humidity,
            number: () => parseNumber(this.entityState),
            temperature: () => this.attributes?.temperature,
            valvePosition: () => this.attributes?.current_position,
            volume: () => this.attributes?.volume_level,
        });
        const showError = (message) => {
            this.controlState.error = message;
        };
        this.numberInput = useNumberInput('number', this.control, {
            getValue: () => this.numberValue,
            getLimits: () => this.numberRange,
            action: (value) => this.actions.setValue(value),
            showError,
        });
        this.temperatureInput = useNumberInput('temperature', this.control, {
            getValue: () => this.currentTemperature,
            getLimits: () => this.temperatureLimits,
            action: (value) => this.actions.setTemperature(value),
            showError,
        });
        this.sliderValues = this.control.values;
    }

    // Computed properties
    get entity() {
        // Return props entity for static data, state for reactive updates
        return this.props.entity;
    }

    get domain() {
        return this.domainValue;
    }

    get permission() {
        return this.props.permission || 'control';
    }

    get entityState() {
        return this.controlState.entityState;
    }

    // Display names only; every comparison uses the raw entityState
    get entityStateLabel() {
        return stateLabel(this.entityState, this.domain);
    }

    getStateLabel(state) {
        return stateLabel(state, this.domain);
    }

    get isOn() {
        return this.controlState.entityState === "on";
    }

    get isOff() {
        return this.controlState.entityState === "off";
    }

    get isLoading() {
        return this.controlState.isLoading;
    }

    get error() {
        return this.controlState.error;
    }

    get attributes() {
        return this.controlState.attributes || {};
    }

    // Get current display value for sliders
    get currentFanPercentage() {
        return this.sliderValues.fanPercentage !== null
            ? this.sliderValues.fanPercentage
            : this.attributes.percentage || 0;
    }

    get currentBrightness() {
        return this.sliderValues.brightness !== null
            ? this.sliderValues.brightness
            : this.attributes.brightness || 0;
    }

    get currentColorTemp() {
        return this.sliderValues.colorTemp !== null
            ? this.sliderValues.colorTemp
            : this.attributes.color_temp_kelvin || this.attributes.min_color_temp_kelvin || 2700;
    }

    get currentCoverPosition() {
        return this.sliderValues.coverPosition !== null
            ? this.sliderValues.coverPosition
            : this.attributes.current_position || 0;
    }

    get currentCoverTiltPosition() {
        return this.sliderValues.coverTiltPosition !== null
            ? this.sliderValues.coverTiltPosition
            : this.attributes.current_tilt_position || 0;
    }

    // Check if light supports RGB-compatible color modes
    get supportsRgbColor() {
        const modes = this.attributes.supported_color_modes || [];
        return modes.some((m) => ['rgb', 'rgbw', 'rgbww', 'hs', 'xy'].includes(m));
    }

    // Convert current rgb_color attribute to hex string for <input type="color">
    get currentRgbHex() {
        const rgb = this.attributes.rgb_color;
        if (rgb && rgb.length >= 3) {
            const toHex = (v) => Math.max(0, Math.min(255, v)).toString(16).padStart(2, '0');
            return `#${toHex(rgb[0])}${toHex(rgb[1])}${toHex(rgb[2])}`;
        }
        return '#ffffff';
    }

    // The controls are disabled then
    get isUnavailable() {
        return isUnavailable(this.entityState, this.domain);
    }

    // Number: the slider shows the same value as the input, which takes exact numbers
    get numberRange() {
        return numberRange(this.attributes);
    }

    get numberValue() {
        const { number } = this.sliderValues;
        return number !== null ? number : parseNumber(stateLabel(this.entityState, this.domain)) ?? "";
    }

    get numberLabel() {
        return this.sliderValues.number !== null ? this.sliderValues.number : this.entityStateLabel;
    }

    async onStepNumber(direction) {
        await this.numberInput.step(direction, this.numberRange.step);
    }

    // Climate and water heater: target temperature
    getTemperatureStep(fallback) {
        return this.attributes?.target_temp_step || fallback;
    }

    get currentTemperature() {
        return this.sliderValues.temperature !== null ? this.sliderValues.temperature : this.attributes?.temperature;
    }

    get temperatureLimits() {
        return { min: this.attributes?.min_temp ?? -Infinity, max: this.attributes?.max_temp ?? Infinity };
    }

    async onStepTemperature(direction, fallback) {
        await this.temperatureInput.step(direction, this.getTemperatureStep(fallback));
    }

    // No unit beside "Not available"
    get unit() {
        const isNumber = this.sliderValues.number !== null || parseNumber(this.entityState) !== null;
        return isNumber ? this.attributes?.unit_of_measurement : undefined;
    }

    get currentHumidity() {
        return this.sliderValues.humidity !== null ? this.sliderValues.humidity : this.attributes?.humidity;
    }

    onHumidityInput(humidity) {
        this.control.input('humidity', parseInt(humidity));
    }

    async onSetHumidity(humidity) {
        await this.control.send('humidity', parseInt(humidity), this.actions.setHumidity);
    }

    get currentVolume() {
        return this.sliderValues.volume !== null ? this.sliderValues.volume : this.attributes?.volume_level || 0;
    }

    onVolumeInput(volume) {
        this.control.input('volume', parseFloat(volume));
    }

    async onSetVolume(volume) {
        await this.control.send('volume', parseFloat(volume), this.actions.setVolume);
    }

    get currentValvePosition() {
        return this.sliderValues.valvePosition !== null
            ? this.sliderValues.valvePosition
            : this.attributes?.current_position || 0;
    }

    onValvePositionInput(position) {
        this.control.input('valvePosition', parseInt(position));
    }

    async onSetValvePosition(position) {
        await this.control.send('valvePosition', parseInt(position), this.actions.setValvePosition);
    }

    // Action handlers for templates
    async onToggle() {
        await this.actions.toggle();
    }

    async onTurnOn() {
        await this.actions.turnOn();
    }

    async onTurnOff() {
        await this.actions.turnOff();
    }

    // Brightness controls
    onBrightnessInput(value) {
        this.control.input('brightness', parseInt(value));
    }

    async onSetBrightness(value) {
        await this.control.send('brightness', parseInt(value), this.actions.setBrightness);
    }

    // Color temperature controls
    onColorTempInput(value) {
        this.control.input('colorTemp', parseInt(value));
    }

    async onSetColorTemp(value) {
        await this.control.send('colorTemp', parseInt(value), this.actions.setColorTemp);
    }

    // RGB color control - converts hex color to [r, g, b] array
    async onSetRgbColor(hexColor) {
        const r = parseInt(hexColor.slice(1, 3), 16);
        const g = parseInt(hexColor.slice(3, 5), 16);
        const b = parseInt(hexColor.slice(5, 7), 16);
        await this.actions.setRgbColor({ rgb_color: [r, g, b] });
    }

    // Effect control
    async onSetEffect(effect) {
        await this.actions.setEffect({ effect });
    }

    // Fan controls
    onPercentageInput(value) {
        this.control.input('fanPercentage', parseInt(value));
    }

    async onSetPercentage(value) {
        await this.control.send('fanPercentage', parseInt(value), this.actions.setPercentage);
    }

    // Cover controls
    async onOpenCover() {
        await this.actions.openCover();
    }

    async onCloseCover() {
        await this.actions.closeCover();
    }

    async onStopCover() {
        await this.actions.stopCover();
    }

    onCoverPositionInput(value) {
        this.control.input('coverPosition', parseInt(value));
    }

    async onSetCoverPosition(value) {
        await this.control.send('coverPosition', parseInt(value), this.actions.setCoverPosition);
    }

    // Media player: tooltip of the repeat button
    get repeatTitle() {
        return repeatTitle(this.attributes.repeat);
    }

    // Cover tilt controls
    async onOpenCoverTilt() {
        await this.actions.openCoverTilt();
    }

    async onCloseCoverTilt() {
        await this.actions.closeCoverTilt();
    }

    async onStopCoverTilt() {
        await this.actions.stopCoverTilt();
    }

    onCoverTiltPositionInput(value) {
        this.control.input('coverTiltPosition', parseInt(value));
    }

    async onSetCoverTiltPosition(value) {
        await this.control.send('coverTiltPosition', parseInt(value), this.actions.setCoverTiltPosition);
    }

    // Climate controls
    async onSetHvacMode(mode) {
        await this.actions.setHvacMode(mode);
    }

    async onSetFanMode(fanMode) {
        await this.actions.setFanMode(fanMode);
    }

    async onSetSwingMode(swingMode) {
        await this.actions.setSwingMode(swingMode);
    }

    // Fan extended controls
    async onSetDirection(direction) {
        await this.actions.setDirection(direction);
    }

    async onOscillate(oscillating) {
        await this.actions.oscillate(oscillating);
    }

    async onSetPresetMode(presetMode) {
        await this.actions.setPresetMode(presetMode);
    }

    // Automation controls
    async onTrigger() {
        await this.actions.trigger();
    }

    // Script controls
    async onRun() {
        await this.actions.run();
    }

    // Scene controls
    async onActivate() {
        await this.actions.activate();
    }

    // Refresh state
    async onRefresh() {
        await this.refresh();
    }

    // Phase 1: Button / Lock / Humidifier controls
    async onPress() {
        await this.actions.press();
    }

    async onLock() {
        await this.actions.lock();
    }

    async onUnlock() {
        await this.actions.unlock();
    }

    async onOpen() {
        await this.actions.open();
    }

    async onSetMode(mode) {
        await this.actions.setMode(mode);
    }

    // Phase 2: Number / Text / Select / Datetime controls
    async onSetValue(value) {
        await this.actions.setValue(value);
    }

    async onSelectOption(option) {
        await this.actions.selectOption(option);
    }

    async onSetDatetime(datetime) {
        await this.actions.setDatetime(datetime);
    }

    // Phase 3: Media Player controls
    async onMediaPlay() {
        await this.actions.mediaPlay();
    }

    async onMediaPause() {
        await this.actions.mediaPause();
    }

    async onMediaStop() {
        await this.actions.mediaStop();
    }

    async onMediaNextTrack() {
        await this.actions.mediaNextTrack();
    }

    async onMediaPreviousTrack() {
        await this.actions.mediaPreviousTrack();
    }

    async onVolumeMute(mute) {
        await this.actions.volumeMute(mute);
    }

    async onSelectSource(source) {
        await this.actions.selectSource(source);
    }

    async onSelectSoundMode(soundMode) {
        await this.actions.selectSoundMode(soundMode);
    }

    async onShuffleSet(shuffle) {
        await this.actions.shuffleSet(shuffle);
    }

    async onRepeatSet(repeat) {
        await this.actions.repeatSet(repeat);
    }

    // Cycle repeat mode: off -> all -> one -> off
    async onRepeatCycle() {
        const current = this.attributes.repeat || 'off';
        const next = current === 'off' ? 'all' : current === 'all' ? 'one' : 'off';
        await this.actions.repeatSet(next);
    }

    // Vacuum controls
    async onStart() {
        await this.actions.start();
    }

    async onStop() {
        await this.actions.stop();
    }

    async onPause() {
        await this.actions.pause();
    }

    async onReturnToBase() {
        await this.actions.returnToBase();
    }

    async onSetFanSpeed(speed) {
        await this.actions.setFanSpeed(speed);
    }

    // Valve controls
    async onOpenValve() {
        await this.actions.openValve();
    }

    async onCloseValve() {
        await this.actions.closeValve();
    }

    async onStopValve() {
        await this.actions.stopValve();
    }

    // Water Heater controls
    async onSetOperationMode(mode) {
        await this.actions.setOperationMode(mode);
    }

    // Alarm Control Panel controls
    async onArmHome(code) {
        await this.actions.armHome(code);
    }

    async onArmAway(code) {
        await this.actions.armAway(code);
    }

    async onArmNight(code) {
        await this.actions.armNight(code);
    }

    async onDisarm(code) {
        await this.actions.disarm(code);
    }

    // Remote controls
    async onSendCommand(command) {
        await this.actions.sendCommand(command);
    }

    // Lawn Mower controls
    async onStartMowing() {
        await this.actions.startMowing();
    }

    async onDock() {
        await this.actions.dock();
    }

    // Phase 5: Todo controls
    async onAddItem(item) {
        await this.actions.addItem(item);
    }

    // Update controls
    async onInstall() {
        await this.actions.install();
    }

    async onSkip() {
        await this.actions.skip();
    }

    // TTS controls
    async onSpeak(message) {
        await this.actions.speak({ message, entity_id: this.entityId });
    }
}

// Register component for <owl-component> tag usage in portal pages
registry.category("public_components").add(
    "odoo_ha_addon.PortalEntityController",
    PortalEntityController
);
