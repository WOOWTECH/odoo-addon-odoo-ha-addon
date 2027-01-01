/** @odoo-module **/

import { Component } from "@odoo/owl";
import { useEntityControl } from "./hooks/useEntityControl";
import { formatUtcDateTime } from "../../util/date_time";
import { repeatTitle, stateLabel } from "../../util/state_label";
import { isUnavailable, numberRange, parseNumber, useControlValues, useNumberInput } from "../../util/control_values";

/**
 * EntityController - Shared component for rendering domain-specific entity controls
 *
 * This component handles all entity domains (switch, light, sensor, climate, etc.)
 * and renders appropriate controls based on the entity's domain.
 *
 * Usage:
 *   <EntityController entity="entityData"/>
 *
 * Where entityData is a plain object with { entity_id, domain, state, attributes, ... }
 */
export class EntityController extends Component {
  static template = "odoo_ha_addon.EntityController";
  static props = {
    entity: { type: Object },
  };

  setup() {
    // Use shared hook for control logic
    const { state, actions, entityId, domain } = useEntityControl(this.props.entity);

    this.state = state;
    this.actions = actions;
    this.entityId = entityId;
    this.domain = domain;

    // Temporary slider values for immediate visual feedback
    this.control = useControlValues({
      fanPercentage: () => this.state.attributes?.percentage,
      brightness: () => this.state.attributes?.brightness,
      colorTemp: () => this.state.attributes?.color_temp_kelvin,
      coverPosition: () => this.state.attributes?.current_position,
      coverTiltPosition: () => this.state.attributes?.current_tilt_position,
      humidity: () => this.state.attributes?.humidity,
      number: () => parseNumber(this.state.entityState),
      temperature: () => this.state.attributes?.temperature,
      valvePosition: () => this.state.attributes?.current_position,
      volume: () => this.state.attributes?.volume_level,
    });
    const showError = (message) => {
      this.state.error = message;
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

  // Helper methods for templates
  get entityData() {
    return this.props.entity;
  }

  // 狀態與模式的顯示名稱；判斷狀態仍使用 state.entityState 原始值
  get entityStateLabel() {
    return stateLabel(this.state.entityState, this.domain);
  }

  get lastChangedLabel() {
    return formatUtcDateTime(this.state.lastChanged);
  }

  getStateLabel(state) {
    return stateLabel(state, this.domain);
  }

  get repeatTitle() {
    return repeatTitle(this.state.attributes.repeat);
  }

  get isOn() {
    return this.state.entityState === 'on';
  }

  get isOff() {
    return this.state.entityState === 'off';
  }

  // Get current display value for sliders (temporary value or actual value)
  get currentFanPercentage() {
    return this.sliderValues.fanPercentage !== null
      ? this.sliderValues.fanPercentage
      : (this.state.attributes?.percentage || 0);
  }

  get currentBrightness() {
    return this.sliderValues.brightness !== null
      ? this.sliderValues.brightness
      : (this.state.attributes?.brightness || 0);
  }

  get currentColorTemp() {
    return this.sliderValues.colorTemp !== null
      ? this.sliderValues.colorTemp
      : (this.state.attributes?.color_temp_kelvin || this.state.attributes?.min_color_temp_kelvin || 2700);
  }

  get currentCoverPosition() {
    return this.sliderValues.coverPosition !== null
      ? this.sliderValues.coverPosition
      : (this.state.attributes?.current_position || 0);
  }

  get currentCoverTiltPosition() {
    return this.sliderValues.coverTiltPosition !== null
      ? this.sliderValues.coverTiltPosition
      : (this.state.attributes?.current_tilt_position || 0);
  }

  // Check if light supports RGB-compatible color modes
  get supportsRgbColor() {
    const modes = this.state.attributes?.supported_color_modes || [];
    return modes.some((m) => ['rgb', 'rgbw', 'rgbww', 'hs', 'xy'].includes(m));
  }

  // Convert current rgb_color attribute to hex string for <input type="color">
  get currentRgbHex() {
    const rgb = this.state.attributes?.rgb_color;
    if (rgb && rgb.length >= 3) {
      const toHex = (v) => Math.max(0, Math.min(255, v)).toString(16).padStart(2, '0');
      return `#${toHex(rgb[0])}${toHex(rgb[1])}${toHex(rgb[2])}`;
    }
    return '#ffffff';
  }

  // The controls are disabled then
  get isUnavailable() {
    return isUnavailable(this.state.entityState, this.domain);
  }

  // Number: the slider shows the same value as the input, which takes exact numbers
  get numberRange() {
    return numberRange(this.state.attributes);
  }

  get numberValue() {
    const { number } = this.sliderValues;
    return number !== null ? number : parseNumber(stateLabel(this.state.entityState, this.domain)) ?? "";
  }

  get numberLabel() {
    return this.sliderValues.number !== null ? this.sliderValues.number : this.entityStateLabel;
  }

  async onStepNumber(direction) {
    await this.numberInput.step(direction, this.numberRange.step);
  }

  // Climate and water heater: target temperature
  getTemperatureStep(fallback) {
    return this.state.attributes?.target_temp_step || fallback;
  }

  get currentTemperature() {
    return this.sliderValues.temperature !== null ? this.sliderValues.temperature : this.state.attributes?.temperature;
  }

  get temperatureLimits() {
    return { min: this.state.attributes?.min_temp ?? -Infinity, max: this.state.attributes?.max_temp ?? Infinity };
  }

  async onStepTemperature(direction, fallback) {
    await this.temperatureInput.step(direction, this.getTemperatureStep(fallback));
  }

  // No unit beside "Not available"
  get unit() {
    const isNumber = this.sliderValues.number !== null || parseNumber(this.state.entityState) !== null;
    return isNumber ? this.state.attributes?.unit_of_measurement : undefined;
  }

  get currentHumidity() {
    return this.sliderValues.humidity !== null ? this.sliderValues.humidity : this.state.attributes?.humidity;
  }

  onHumidityInput(humidity) {
    this.control.input('humidity', parseInt(humidity));
  }

  async onSetHumidity(humidity) {
    await this.control.send('humidity', parseInt(humidity), this.actions.setHumidity);
  }

  get currentVolume() {
    return this.sliderValues.volume !== null ? this.sliderValues.volume : this.state.attributes?.volume_level || 0;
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
      : this.state.attributes?.current_position || 0;
  }

  onValvePositionInput(position) {
    this.control.input('valvePosition', parseInt(position));
  }

  async onSetValvePosition(position) {
    await this.control.send('valvePosition', parseInt(position), this.actions.setValvePosition);
  }

  // Domain-specific action wrappers (called from templates)
  async onToggle() {
    await this.actions.toggle();
  }

  onBrightnessInput(value) {
    this.control.input('brightness', parseInt(value));
  }

  async onSetBrightness(value) {
    await this.control.send('brightness', parseInt(value), this.actions.setBrightness);
  }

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

  // Automation domain actions
  async onTurnOn() {
    await this.actions.turnOn();
  }

  async onTurnOff() {
    await this.actions.turnOff();
  }

  async onTrigger() {
    await this.actions.trigger();
  }

  // Scene domain actions
  async onActivate() {
    await this.actions.activate();
  }

  // Script domain actions
  async onRun() {
    await this.actions.run();
  }

  // Cover domain actions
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

  // Cover tilt actions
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

  // Fan domain actions
  onPercentageInput(value) {
    this.control.input('fanPercentage', parseInt(value));
  }

  async onSetPercentage(value) {
    await this.control.send('fanPercentage', parseInt(value), this.actions.setPercentage);
  }

  async onSetDirection(direction) {
    await this.actions.setDirection(direction);
  }

  async onOscillate(oscillate) {
    await this.actions.oscillate(oscillate);
  }

  async onSetPresetMode(presetMode) {
    await this.actions.setPresetMode(presetMode);
  }

  // Climate domain actions
  async onSetHvacMode(mode) {
    await this.actions.setHvacMode(mode);
  }

  async onSetFanMode(fanMode) {
    await this.actions.setFanMode(fanMode);
  }

  async onSetSwingMode(swingMode) {
    await this.actions.setSwingMode(swingMode);
  }

  // Climate preset mode is handled by onSetPresetMode (shared with fan domain)

  // Phase 1: Button / Lock / Humidifier actions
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

  // Phase 2: Number / Text / Select / Datetime actions
  async onSetValue(value) {
    await this.actions.setValue(value);
  }

  async onSelectOption(option) {
    await this.actions.selectOption(option);
  }

  async onSetDatetime(datetime) {
    await this.actions.setDatetime(datetime);
  }

  // Phase 3: Media Player actions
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
    const current = this.state.attributes?.repeat || 'off';
    const next = current === 'off' ? 'all' : current === 'all' ? 'one' : 'off';
    await this.actions.repeatSet(next);
  }

  // Vacuum actions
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

  // Valve actions
  async onOpenValve() {
    await this.actions.openValve();
  }

  async onCloseValve() {
    await this.actions.closeValve();
  }

  async onStopValve() {
    await this.actions.stopValve();
  }

  // Water Heater actions
  async onSetOperationMode(mode) {
    await this.actions.setOperationMode(mode);
  }

  // Alarm Control Panel actions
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

  // Remote actions
  async onSendCommand(command) {
    await this.actions.sendCommand(command);
  }

  // Lawn Mower actions
  async onStartMowing() {
    await this.actions.startMowing();
  }

  async onDock() {
    await this.actions.dock();
  }

  // Phase 5: Todo actions
  async onAddItem(item) {
    await this.actions.addItem(item);
  }

  // Update actions
  async onInstall() {
    await this.actions.install();
  }

  async onSkip() {
    await this.actions.skip();
  }

  // TTS actions
  async onSpeak(message) {
    await this.actions.speak({ message, entity_id: this.entityId });
  }
}
