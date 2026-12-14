# 233 integration for U1 2.2.0.262, with nozzle handlers from this stock release.
from . import extruder_ace as provider
from .extruder_ace import *

class PrinterExtruder(provider.PrinterExtruder):
    def __init__(self, config, extruder_num):
        super().__init__(config, extruder_num)
        if getattr(self,'xy_park_position',None) is not None:
            cmd = ('MOVE_TO_MANUAL_CLEAN_NOZZLE_POSITION_' + self.name).upper()
            self.printer.lookup_object('gcode').register_command(cmd, self.cmd_MOVE_TO_MANUAL_CLEAN_NOZZLE_POSITION)

    def _handle_control_nozzle_diameter(self, web_request):
        try:
            extruder_index = web_request.get_int('extruder', None)
            nozzle_diameter = web_request.get_float('diameter', None)

            if extruder_index is None:
                raise ValueError("extruder must be specified!")
            extruder_obj = self.printer.lookup_object('extruder', None)
            if extruder_index != 0:
                extruder_obj = self.printer.lookup_object(f'extruder{extruder_index}', None)
            if extruder_obj is None:
                raise ValueError("extruder not found!")

            if nozzle_diameter is None:
                raise ValueError("diameter must be specified!")
            if nozzle_diameter not in VALID_NOZZLE_DIAMETERS:
                raise ValueError(f"nozzle_diameter error: {nozzle_diameter}")

            print_stats = self.printer.lookup_object('print_stats', None)
            if print_stats is not None and print_stats.state in ['printing', 'paused']:
                raise ValueError("Cannot change nozzle diameter during printing!")

            extruder_obj.nozzle_config_info['version'] = self.printer.get_start_args().get('software_version')
            extruder_obj._set_nozzle_diameter(nozzle_diameter)

            flow_calibrator = self.printer.lookup_object('flow_calibrator', None)
            if flow_calibrator is not None:
                try:
                    flow_calibrator.reset_calibrate_k(extruder_index)
                except Exception:
                    logging.exception("[extruder] failed to reset flow k")

            web_request.send({'state': 'success'})

        except Exception as e:
            web_request.send({'state': 'error', 'message': str(e)})

    def _handle_control_nozzle_properties(self, web_request):
        try:
            logging.info(f"[extruder] wb, control_nozzle_properties: {web_request.get_raw_parameters()}")

            extruder_index = web_request.get_int('extruder', None)
            nozzle_diameter = web_request.get_float('diameter', None)
            nozzle_volume_type = web_request.get('volume_type', None)

            if extruder_index is None:
                raise ValueError("extruder must be specified!")
            extruder_obj = self.printer.lookup_object('extruder', None)
            if extruder_index != 0:
                extruder_obj = self.printer.lookup_object(f'extruder{extruder_index}', None)
            if extruder_obj is None:
                raise ValueError("extruder not found!")

            print_stats = self.printer.lookup_object('print_stats', None)
            if print_stats is not None and print_stats.state in ['printing', 'paused']:
                raise ValueError("Cannot change nozzle properties during printing!")

            if nozzle_diameter is not None:
                if nozzle_diameter not in VALID_NOZZLE_DIAMETERS:
                    raise ValueError(f"nozzle_diameter error: {nozzle_diameter}")
                extruder_obj._set_nozzle_diameter(nozzle_diameter, save=False)

            if nozzle_volume_type is not None:
                if nozzle_volume_type not in VALID_NOZZLE_VOLUME_TYPES:
                    raise ValueError(f"nozzle_volume_type error: {nozzle_volume_type}")
                extruder_obj._set_nozzle_volume_type(nozzle_volume_type, save=False)

            extruder_obj.nozzle_config_info['version'] = self.printer.get_start_args().get('software_version')

            if not extruder_obj.printer.update_snapmaker_config_file(extruder_obj.nozzle_config_path, extruder_obj.nozzle_config_info):
                logging.error("failed to save nozzle properties")

            flow_calibrator = self.printer.lookup_object('flow_calibrator', None)
            if flow_calibrator is not None:
                try:
                    flow_calibrator.reset_calibrate_k(extruder_index)
                except Exception:
                    logging.exception("[extruder] failed to reset flow k")

            web_request.send({'state': 'success'})
        except Exception as e:
            web_request.send({'state': 'error', 'message': str(e)})

    def cmd_MOVE_TO_MANUAL_CLEAN_NOZZLE_POSITION(self, gcmd):
        gcode_move = self.printer.lookup_object('gcode_move')
        toolhead = self.printer.lookup_object('toolhead')
        current_extruder = toolhead.get_extruder()
        target_x = gcmd.get_float('X', 135.0)
        target_y = gcmd.get_float('Y', 5.0)
        target_z = gcmd.get_float('Z', None)
        speed = gcmd.get_float('SPEED', 300.)
        accel = gcmd.get_float('ACCEL', None)
        need_wait_move = gcmd.get_int('WAIT_MOVE', 0)

        if need_wait_move:
            toolhead.wait_moves()

        if not self.check_xy_homing():
            raise gcmd.error("Activate extruder must home XY first")

        if current_extruder is None:
            raise gcmd.error("Activate extruder must select extruder first")

        pos = toolhead.get_position()
        y_idle_position = current_extruder.y_idle_position
        if target_z is None:
            target_z = pos[2]

        if target_y > y_idle_position:
            raise gcmd.error(f"Target Y position must be less than {y_idle_position}")

        gcode_move_status = gcode_move.get_status()
        gcode_move.absolute_coord = True
        old_accel = toolhead.max_accel

        try:
            if accel is None:
                accel = old_accel

            if not ((abs(pos[0] - target_x) < 0.000001) and \
                    (abs(pos[1] - target_y) < 0.000001) and \
                    (abs(pos[2] - target_z) < 0.000001)):
                toolhead.max_accel = accel
                toolhead._calc_junction_deviation()
                toolhead.manual_move([None, None, target_z], speed)
                if pos[1] > y_idle_position:
                    toolhead.manual_move([None, y_idle_position, None], speed)
                    toolhead.manual_move([target_x, target_y, None], speed)
                else:
                    toolhead.manual_move([target_x, target_y, None], speed)

        except Exception as e:
            raise gcmd.error("MOVE_TO_MANUAL_CLEAN_NOZZLE_POSITION failed: %s" % (e,))

        finally:
            toolhead.max_accel = old_accel
            toolhead._calc_junction_deviation()
            toolhead.wait_moves()
            if not gcode_move_status['absolute_coordinates']:
                gcode_move.absolute_coord = False

def add_printer_objects(config):
    provider.STRUCTURED_CODE_LIST = []
    printer = config.get_printer()
    extruder_list = []
    park_position_config = park_check_config = None
    for i in range(99):
        section = 'extruder'
        if i:
            section = 'extruder%d' % (i,)
        if not config.has_section(section):
            break
        if 0 == i:
            extruder_switch_recorder = ExtruderSwitchRecorder(config.getsection(section))
            printer.add_object('extruder_switch_recorder', extruder_switch_recorder)
        pe = PrinterExtruder(config.getsection(section), i)
        if 0 == i:
            pe.active_binding_probe()
            park_check_config = pe.park_detector
            park_position_config = pe.xy_park_position
        else:
            if (park_check_config is None and pe.park_detector is not None) or (park_check_config is not None and pe.park_detector is None):
                raise config.error("park_detector config mismatch,  extruder: {},  {}: {} !!!".format(
                                  ['None', 'config'][park_check_config is not None],
                                  pe.name, ['None', 'config'][pe.park_detector is not None]))

            if (park_position_config is None and pe.xy_park_position is not None) or (park_position_config is not None and pe.xy_park_position is None):
                raise config.error("xy_park_position config mismatch, extruder: {},  {}: {} !!!".format(
                    ['None', 'config'][park_position_config is not None],
                    pe.name, ['None', 'config'][pe.xy_park_position is not None]))
        extruder_list.append(pe)
        printer.add_object(section, pe)
    printer.add_object('extruder_list', extruder_list)
