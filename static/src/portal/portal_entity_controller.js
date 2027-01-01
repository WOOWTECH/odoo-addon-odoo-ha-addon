/** @odoo-module **/

import { Component, useState, onMounted, onWillUnmount, onWillUpdateProps } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { _t } from "@web/core/l10n/translation";
import { usePortalEntityControl } from "./hooks/usePortalEntityControl";
import { repeatTitle, stateLabel } from "../util/state_label";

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
        this.sliderValues = useState({
            fanPercentage: null,
            brightness: null,
            colorTemp: null,
            coverPosition: null,
            coverTiltPosition: null,
        });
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
    onBrightnessInput(brightness) {
        this.sliderValues.brightness = parseInt(brightness);
    }

    async onSetBrightness(brightness) {
        const finalValue = parseInt(brightness);
        this.sliderValues.brightness = finalValue;

        try {
            await this.actions.setBrightness(finalValue);
            setTimeout(() => {
                this.sliderValues.brightness = null;
            }, 1000);
        } catch (e) {
            this.sliderValues.brightness = null;
        }
    }

    // Color temperature controls
    onColorTempInput(colorTemp) {
        this.sliderValues.colorTemp = parseInt(colorTemp);
    }

    async onSetColorTemp(colorTemp) {
        const finalValue = parseInt(colorTemp);
        this.sliderValues.colorTemp = finalValue;

        try {
            await this.actions.setColorTemp(finalValue);
            setTimeout(() => {
                this.sliderValues.colorTemp = null;
            }, 1000);
        } catch (e) {
            this.sliderValues.colorTemp = null;
        }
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
    onPercentageInput(percentage) {
        this.sliderValues.fanPercentage = parseInt(percentage);
    }

    async onSetPercentage(percentage) {
        const finalValue = parseInt(percentage);
        this.sliderValues.fanPercentage = finalValue;

        try {
            await this.actions.setPercentage(finalValue);
            setTimeout(() => {
                this.sliderValues.fanPercentage = null;
            }, 1000);
        } catch (e) {
            this.sliderValues.fanPercentage = null;
        }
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

    onCoverPositionInput(position) {
        this.sliderValues.coverPosition = parseInt(position);
    }

    async onSetCoverPosition(position) {
        const finalValue = parseInt(position);
        this.sliderValues.coverPosition = finalValue;

        try {
            await this.actions.setCoverPosition(finalValue);
            setTimeout(() => {
                this.sliderValues.coverPosition = null;
            }, 1000);
        } catch (e) {
            this.sliderValues.coverPosition = null;
        }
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

    onCoverTiltPositionInput(position) {
        this.sliderValues.coverTiltPosition = parseInt(position);
    }

    async onSetCoverTiltPosition(position) {
        const finalValue = parseInt(position);
        this.sliderValues.coverTiltPosition = finalValue;

        try {
            await this.actions.setCoverTiltPosition(finalValue);
            setTimeout(() => {
                this.sliderValues.coverTiltPosition = null;
            }, 1000);
        } catch (e) {
            this.sliderValues.coverTiltPosition = null;
        }
    }

    // Climate controls
    async onSetTemperature(temperature) {
        await this.actions.setTemperature(parseFloat(temperature));
    }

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

    async onSetHumidity(humidity) {
        await this.actions.setHumidity(parseInt(humidity));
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

    async onSetVolume(volume) {
        await this.actions.setVolume(parseFloat(volume));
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

    async onSetValvePosition(position) {
        await this.actions.setValvePosition(parseInt(position));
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
