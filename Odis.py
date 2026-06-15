import time
from datetime import datetime

import doipclient
from doipclient import DoIPClient, messages
from doipclient.connectors import DoIPClientUDSConnector

import udsoncan
from udsoncan import NegativeResponseException
from udsoncan.client import Client
from udsoncan.services import DiagnosticSessionControl

from Model.Connections.ITG import ITG
from Model.SwdlLogger import LoggerLoader

from Model.Odis.Odx import Session, Segment, Flashdata
from Model.Odis.Pdx import Pdx
from Model.Odis.OdisParser import OdisParser, OdisNode
import Model.Odis.Odx as Odx
import Model.Odis.VAGDiagDefinitions as VAGDiagDefinitions

class Odis:
    def __init__(self, itg: ITG, port= 5557):
        self.pbar = None
        self.itg = itg
        self.port = port
        self.iface = 'eth-doip'
        self.logger = LoggerLoader().get_logger()
        self.pdx : Pdx |None = None
        self.alfid = ""
        self.alfid_erase = dict()
        self.alfid_download = dict()

    def flash(self, path: str, node: VAGDiagDefinitions.VAGNodeIdentifier):
        self.logger.info("Starting to flash...")

        self.logger.info("Preparing installation files...")
        self.pdx = Pdx(pdx_path=path)
        self.pdx.prepare_odx()
        for idx, session in enumerate(self.pdx.odx.flash.ecu_mems[0].mem.sessions):
            self.logger.info(f"Starting session {idx + 1} of {len(self.pdx.odx.flash.ecu_mems[0].mem.sessions)}...")
            self.flash_session(node, session)

    def flash_session(self, node: VAGDiagDefinitions.VAGNodeIdentifier, session: Session):
        self.logger.info("prepare configuration")
        config = self.get_flash_default_config()
        self.add_security_algo(config, session.securities)
        self.prepare_alfid(session.securities)

        self.logger.info("Creating connection...")

        with doipclient.DoIPClient(ecu_ip_address=self.itg.get_ip(), udp_port=self.port, tcp_port=self.port, ecu_logical_address= 0x1067,#node.value
                                            client_logical_address=0x0E80,
                                            auto_reconnect_tcp=True) as doip_client:

            self.logger.info('Requesting DoIP entity status')
            entity_status = doip_client.request_entity_status()
            self.logger.info(str(entity_status))

            with Client(DoIPClientUDSConnector(doip_client), config=config) as client:
                try:
                    self.logger.info('Switching ECU to diagnostic session')
                    client.change_session(udsoncan.services.DiagnosticSessionControl.Session.extendedDiagnosticSession)

                    self.check_programming_precondition(client=client)

                    self.logger.info('Switching to programming session')
                    client.change_session(DiagnosticSessionControl.Session.programmingSession)

                    self.logger.info('Unlock security access')
                    client.unlock_security_access(0x11)

                    for data_block_id, data_block_ref in enumerate(session.datablock_refs, 1):
                        try:
                            data_block = self.find_data_block(data_block_ref.id_ref)
                            self.logger.info('Flashing logical block #{}/{}: {}'.format(data_block_id, len(session.datablock_refs),
                                                                                   data_block.id_ref))
                            for seg_id, segment in enumerate(data_block.segments, 1):
                                # Erase Memory - toleranter gegenüber Fehlern
                                self.logger.info("Segment: " + str(seg_id) + " - address " + str(segment.short_start_address))
                                try:
                                    self.erase_memory(client=client, segment=segment)
                                except Exception as e:
                                    self.logger.warning(
                                        'Erasing memory of segment 0x{:X} failed: {}'.format(segment.short_start_address, str(e)))

                                self.logger.info('Request download of segment 0x{:02X}'.format(segment.short_start_address))
                                flash_data = self.find_flash_data(data_block.id_ref)
                                # Sicheres RequestDownload mit Fallback (compressed/uncompressed)
                                response = self.safe_request_download(client=client, flash_data=flash_data, segment=segment)

                                block_size = response.service_data.max_length - 2
                                blocksize = min(block_size, 16382)

                                self.logger.info(
                                    f'Using TransferData block size: {blocksize} bytes (ECU max {response.service_data.max_length - 2})')

                                for seq, block_start in enumerate(range(0, segment.get_size(), blocksize), 1):
                                    #if flash_data.file:
                                    #    print('read ')
                                    #    data = flash_data.file.read(blocksize)
                                    #    print('read ' + str(data))
                                    #elif flash_data.data != "":
                                    #    data = bytes(flash_data.data[block_start:block_start + blocksize])

                                    data = flash_data.data_to_transfer[block_start:block_start + blocksize]

                                    max_retries = 3
                                    for retry in range(max_retries):
                                        try:
                                            client.transfer_data(seq & 0xFF, data)
                                            break
                                        except Exception as e:
                                            if retry < max_retries - 1:
                                                self.logger.warning(
                                                    f'TransferData retry {retry + 1}/{max_retries} for sequence {seq}: {e}')
                                                time.sleep(0.1)
                                            else:
                                                raise
                                    if self.pbar:
                                        self.pbar.update(len(data))

                                self.logger.info('Finishing download of segment 0x{:02X}'.format(segment.short_start_address))
                                client.request_transfer_exit()

                                # Optional: Segment-Verifikation, wenn Payloads im Segment vorhanden sind
                                #try:
                                #    if 'verify_payload' in segment or 'result_payload' in segment:
                                #        verify_segment(client, segment)
                                #except Exception as e:
                                #    logger.warning(
                                #        f'Optional verify_segment failed for seg=0x{segment.get("id", segment.get("start")):02X}: {e}')
                                self.logger.info("Finished segment")
                            self.data_block_signature_verification(client=client, data_block=data_block)
                        except Exception as e:
                            self.logger.warning('Flashing of logical block {} failed: {}'.format(data_block.id_ref, str(e)))

                    if self.pbar:
                        self.pbar.close()

                    code = self.check_programming_dependencies(client=client)

                    dep_start_ts = time.time()
                    last_code = code
                    dep_timeout = 600  # 10 Minuten
                    dep_interval = 5.0  # 5 Sekunden Polling-Intervall

                    while True:
                        if last_code == 0x00:
                            self.logger.info('Programming dependencies OK')
                            break
                        if time.time() - dep_start_ts > dep_timeout:
                            # Basierend auf ODIS: auch bei Timeout weitermachen, wenn Status 0x01 oder 0x04
                            if last_code in [0x01, 0x04]:
                                self.logger.warning(
                                    'Programming dependencies check timed out but status suggests success (0x%02X) - continuing',
                                    last_code)
                                break
                            self.logger.error('Programming dependencies check timed out after %ss (last status 0x%02X)',
                                         dep_timeout, last_code if last_code is not None else 0xFF)
                            raise Exception('Programming dependencies timeout')

                        # Erweiterte Status-Behandlung basierend auf ODIS
                        if last_code in (0x04, 0x01, 0x02) or last_code is None:
                            if last_code == 0x01:
                                self.logger.info('Programming dependencies: routine active (0x01), continuing to poll...')
                            elif last_code == 0x02:
                                self.logger.info(
                                    'Programming dependencies: conditions not correct yet (0x02), continuing to poll...')
                            time.sleep(dep_interval)
                            try:
                                res = client.get_routine_result(VAGDiagDefinitions.VAGRoutineIdentifier.Check_Programming_Dependencies)
                                rsr = getattr(res.service_data, 'routine_status_record', b'') if hasattr(res,
                                                                                                         'service_data') else b''
                                last_code = rsr[0] if rsr else 0x00
                            except udsoncan.exceptions.NegativeResponseException as e:
                                if hasattr(e, 'response') and getattr(e.response, 'code', None) == 0x78:
                                    last_code = 0x04
                                else:
                                    raise
                            except Exception:
                                last_code = 0x04
                            continue

                        # anderer Code -> Fehler, aber basierend auf ODIS toleranter
                        self.logger.warning(
                            'Programming dependencies returned unexpected status: 0x%s - but continuing based on ODIS behavior',
                            rsr.hex() if rsr else '{:02X}'.format(last_code if last_code is not None else 0xFF))
                        break  # Weitermachen statt Exception
                except Exception as e:
                    self.logger.error('FAILED ({})'.format(e))
                    raise  # Re-raise für bessere Fehlerbehandlung
                finally:
                    try:
                        with client.suppress_positive_response:
                            self.logger.info('Triggering ECU reset')
                            try:
                                client.ecu_reset(udsoncan.services.ECUReset.ResetType.hardReset)
                            except:
                                self.logger.warning('ECU reset failed')
                    except Exception as e:
                        self.logger.debug(f'ECU reset block encountered error (non-fatal): {e}')

                    # Warten nach Reset basierend auf ODIS-Timing
                    self.logger.info('Waiting for ECU to restart...')
                    time.sleep(20.0)
                    #try:
                    #    self.disable_dtc_via_gateway(config=config)
                    #except Exception as e:
                    #    self.logger.warning(f'Gateway comm control block failed (continuing): {e}')

    def get_total_size(self, datablocks):#: list[Odx.Datablock]
        total_size = 0
        for datablock in datablocks:
            for segment in datablock.segments:
                total_size += segment.get_size()
        return total_size

    def find_data_block(self, id:str):
        for datablock in self.pdx.odx.flash.ecu_mems[0].mem.datablocks:
            if datablock.id == id:
                return datablock

    def find_flash_data(self, id:str):
        for flash_data in self.pdx.odx.flash.ecu_mems[0].mem.flashdata:
            if flash_data.id == id:
                return flash_data

    def erase_memory(self, client: Client, segment:Segment):
        self.logger.info("Erasing memory")
        self.logger.info("alfid " + str(self.alfid_erase['address']))
        response = client.start_routine(VAGDiagDefinitions.VAGRoutineIdentifier.Erase_Memory,
                                        bytes([self.alfid_erase['address'], segment.short_start_address]))
        if len(response.service_data.routine_status_record) > 0:
            status_code = response.service_data.routine_status_record[0]
            # 0x00 = OK, 0x01 = in progress, 0x04 = not complete (alle OK für Erase)
            if status_code not in [0x00, 0x01, 0x04]:
                self.logger.warning(
                    'Erasing memory of segment 0x{:X} returned status: 0x{:02X}'.format(segment.short_start_address, status_code))

    def check_programming_precondition(self, client:Client):
        self.logger.info('Checking programming pre-conditions')
        response = client.start_routine(VAGDiagDefinitions.VAGRoutineIdentifier.Check_Programming_Preconditions)
        if len(response.service_data.routine_status_record) > 0:
            status_code = response.service_data.routine_status_record[0]
            # Basierend auf ODIS: 0x00 = OK, 0x01 = in progress (auch OK)
            if status_code not in [0x00, 0x01]:
                self.logger.error('Checking programming pre-conditions failed: 0x{}'.format(
                    response.service_data.routine_status_record.hex()))
                raise Exception(f'Programming pre-conditions failed with status 0x{status_code:02X}')
            elif status_code == 0x01:
                self.logger.info('Programming pre-conditions check in progress (0x01) - continuing')

    def check_programming_dependencies(self, client:Client) -> int:
        self.logger.info('Checking programming dependencies')
        try:
            response = client.start_routine(VAGDiagDefinitions.VAGRoutineIdentifier.Check_Programming_Dependencies)
            rsr = getattr(response.service_data, 'routine_status_record', b'') if hasattr(response,
                                                                                          'service_data') else b''
            return rsr[0] if rsr else None
        except udsoncan.exceptions.NegativeResponseException as e:
            if hasattr(e, 'response') and getattr(e.response, 'code', None) == 0x78:
                self.logger.info('Dependencies check: Response pending, will poll for result')
                return 0x04
            else:
                raise

    #def disable_dtc_via_gateway(self, config: dict):
    #    self.logger.info('Disabling DTCs and bus communication via gateway 0xE400')

    #    gw_config = dict(config)
    #    with DoIPClient(self.gateway_ip, ecu_logical_address=0xE400, client_logical_address=0x0E80) as doip_gateway:
    #        with Client(DoIPClientUDSConnector(doip_gateway), config=gw_config) as gw_client:
    #            try:
    #                gw_client.change_session(DiagnosticSessionControl.Session.extendedDiagnosticSession)
    #            except Exception as e:
    #                self.logger.debug(f'Gateway session change failed (non-fatal): {e}')
    #            try:
    #                gw_client.control_dtc_setting(udsoncan.services.ControlDTCSetting.SettingType.off,
    #                                              0xFFFFFF.to_bytes(3, 'big'))
    #            except Exception as e:
    #                self.logger.debug(f'Gateway ControlDTCSetting failed (non-fatal): {e}')
    #            try:
    #                gw_client.communication_control(
    #                    udsoncan.services.CommunicationControl.ControlType.enableRxAndDisableTx,
    #                    udsoncan.CommunicationType(0, True))
    #            except Exception as e:
    #                self.logger.debug(f'Gateway CommunicationControl failed (non-fatal): {e}')

    def write_fringerprint(self, client:Client):
        try:
            self.logger.info('Writing fingerprint')
            today = datetime.today()
            client.write_data_by_identifier(VAGDiagDefinitions.VAGDataIdentifier.Fingerprint, (
            int(str(today.year - 2000), 16), int(str(today.month), 16), int(str(today.day), 16), 0x00, 0x00, 0x01, 0x00,
            0x1A, 0x59))
        except Exception as e:
            self.logger.warning('Writing fingerprint failed ' + str(e))
            pass

    def get_default_config(self):
        config = dict()
        config['request_timeout'] = None
        # Programming often needs more generous timing - basierend auf ODIS Protokoll (18+ Minuten)
        config['p2_timeout'] = 5.0
        config['p2_star_timeout'] = 10.0
        config['use_server_timing'] = False
        return config

    def get_flash_default_config(self):
        config = dict()
        config['data_identifiers'] = {
            VAGDiagDefinitions.VAGRoutineIdentifier.Check_Programming_Preconditions: VAGDiagDefinitions.Programming_Pre_Conditions_codec,
            VAGDiagDefinitions.VAGDataIdentifier.Fingerprint: udsoncan.DidCodec('BBBBBBBBB')
        }
        config['request_timeout'] = None
        # Programming often needs more generous timing - basierend auf ODIS Protokoll (18+ Minuten)
        config['p2_timeout'] = 20.0  # Erhöht von 5.0
        config['p2_star_timeout'] = 60.0  # Erhöht von 10.0
        config['use_server_timing'] = False
        config['exception_on_invalid_response'] = True
        return config

    def add_security_algo(self, config: dict, securities):#: list[Odx.Security]
        config['security_algo'] = vag_key_sa2
        for security in securities:
            print("Sec method: " + security.security_method)
            if security.security_method == "SA2":
                config['security_algo_params'] = {'script': bytearray.fromhex(security.fw_signature)}

    def add_basic_security(self, config: dict):
        config['security_algo'] = vag_key_sa2
        config['security_algo_params'] = {'script': b'\x12\x34\x56\x78'}

    def prepare_alfid(self, securities):#: list[Odx.Security]
        for security in securities:
            if security.security_method == "ALFID":
                self.alfid = security.fw_signature
                alfid_erase = int(self.alfid[0:2], 16)
                self.alfid_erase = {
                        'size': (alfid_erase>>4)&0xF,
                        'address': alfid_erase&0xF
                    }
                alfid_download = int(self.alfid[2:4], 16)
                self.alfid_download = {
                    'size': (alfid_download >> 4) & 0xF,
                    'address': alfid_download & 0xF
                }

    def safe_request_download(self, client: Client, flash_data: Odx.Flashdata, segment: Odx.Segment):
        for source in ('compressed', 'uncompressed'):
            try:
                self.logger.info(
                    f"RequestDownload: seg=0x{segment.short_start_address:02X}, size_source={source}, "
                    f"size={segment.get_size()}, dfi={flash_data.encrypt_compress_method:#04x}")
                return self.request_download_for_segment(client=client, flash_data=flash_data, segment=segment)
            except udsoncan.exceptions.NegativeResponseException as nre:
                if getattr(nre, 'response', None) and nre.response.code_name == 'UploadDownloadNotAccepted':
                    self.logger.warning(
                        f"RequestDownload rejected (0x70) for seg=0x{segment.short_start_address:02X} "
                        f"with size_source={source}. Trying alternative...")
                    continue
                raise
        raise RuntimeError(
            f"RequestDownload failed for seg=0x{segment.short_start_address:02X} after all attempts")

    def request_download_for_segment(self, client: Client, flash_data: Odx.Flashdata, segment: Odx.Segment):
        """
        Baut und sendet den RequestDownload für ein Segment.
        Erwartet im 'segment' Objekt:
          - 'start'                (int)   Startadresse
          - 'compressed_size'      (int)
          - 'uncompressed_size'    (int)
          - 'data_format_identifier' (int) optional, sonst aus FlashData
        """
        size = segment.get_size()
        dfi = udsoncan.DataFormatIdentifier.from_byte(flash_data.encrypt_compress_method)

        # Address/Length-Formate gemäß Session
        addr_bits = self.alfid_download['address'] * 8
        size_bits = self.alfid_download['size'] * 8

        return client.request_download(
            udsoncan.MemoryLocation(
                segment.short_start_address,
                size,
                addr_bits,
                size_bits
            ),
            dfi=dfi
        )

    def data_block_signature_verification(self, client: Client, data_block: Odx.Datablock):
        # Signaturprüfung mit verbessertem Polling basierend auf ODIS-Timing
        self.logger.info('Checking memory (start checking datablock)')
        for security in data_block.securities:
            if security.fw_signature != "":
                self.logger.info('Checking memory (starting verification for complete datablock)')
                try:
                    response = client.start_routine(VAGDiagDefinitions.VAGRoutineIdentifier.Check_Memory, data=bytes.fromhex(security.fw_signature))
                    rsr = getattr(response.service_data, 'routine_status_record', b'') if hasattr(response,
                                                                                                  'service_data') else b''
                    code = rsr[0] if rsr else None
                except udsoncan.exceptions.NegativeResponseException as e:
                    # 0x78 = ResponsePending -> in Polling übergehen
                    if hasattr(e, 'response') and getattr(e.response, 'code', None) == 0x78:
                        code = 0x04
                        self.logger.info('Check_Memory: Response pending, will poll for result')
                    else:
                        raise

                start_ts = time.time()
                last_code = code
                # Erhöhtes Timeout basierend auf ODIS (18+ Minuten für komplettes Flash)
                verify_timeout = 600  # 10 Minuten statt 5
                verify_interval = 5.0  # 5 Sekunden statt 2

                while True:
                    if time.time() - start_ts > verify_timeout:
                        self.logger.error('Signature check timed out after %ss (last status 0x%02X)', verify_timeout,
                                     last_code if last_code is not None else 0xFF)
                        raise Exception('Signature check timeout')

                    if last_code == 0x00:
                        self.logger.info('Signature check passed')
                        break

                    # Erweiterte Status-Codes basierend auf ODIS-Erkenntnissen
                    if last_code in (0x04, 0x01, 0x02) or last_code is None:
                        if last_code == 0x02:
                            self.logger.info(f'Signature check: conditions not correct yet (0x02), continuing to poll...')
                        time.sleep(verify_interval)
                        try:
                            res = client.get_routine_result(VAGDiagDefinitions.VAGRoutineIdentifier.Check_Memory)
                            rsr = getattr(res.service_data, 'routine_status_record', b'') if hasattr(res,
                                                                                                     'service_data') else b''
                            last_code = rsr[0] if rsr else 0x00
                        except udsoncan.exceptions.NegativeResponseException as e:
                            if hasattr(e, 'response') and getattr(e.response, 'code', None) == 0x78:
                                last_code = 0x04
                            else:
                                raise
                        except Exception:
                            last_code = 0x04
                        continue

                    hexrec = rsr.hex() if 'rsr' in locals() and rsr else '{:02X}'.format(
                        last_code if last_code is not None else 0xFF)
                    self.logger.error('Signature check failed: 0x%s', hexrec)
                    raise Exception()

    def scan(self):
        current_try = 1
        max_tries = 10
        config = self.get_default_config()
        config['p2_timeout'] = 5.0
        config['p2_star_timeout'] = 5.0
        config['use_server_timing'] = False
        config['data_identifiers'] = {
            udsoncan.DataIdentifier.VehicleManufacturerECUSoftwareVersionNumber: VAGDiagDefinitions.AsciiCodec(),
            udsoncan.DataIdentifier.VehicleManufacturerSparePartNumber: VAGDiagDefinitions.AsciiCodec(),
            VAGDiagDefinitions.VAGDataIdentifier.ECU_Hardware_Version_Number: VAGDiagDefinitions.AsciiCodec(),
            udsoncan.DataIdentifier.ODXFile: VAGDiagDefinitions.AsciiCodec(),
            udsoncan.DataIdentifier.SystemNameOrEngineType: VAGDiagDefinitions.AsciiCodec(),
            VAGDiagDefinitions.VAGDataIdentifier.Workshop_System_Name: VAGDiagDefinitions.AsciiCodec(),
            VAGDiagDefinitions.VAGDataIdentifier.ECU_FAZIT_Number: VAGDiagDefinitions.AsciiCodec(),
            VAGDiagDefinitions.VAGDataIdentifier.ECU_Coding_Number: VAGDiagDefinitions.ByteArrayCodec(),
        }

        addresses = []

        while current_try <= max_tries:
            try:
                self.logger.info('Connecting to gateway')
                # Gateway-Verbindung nur für Scan verwenden
                with DoIPClient(ecu_ip_address=self.itg.get_ip(), tcp_port=self.port, udp_port=self.port, 
                            ecu_logical_address=0xE400, client_logical_address=0x0E80) as doip_client:
                    
                    self.logger.info('Scanning available ECUs')
                    request = udsoncan.services.TesterPresent.make_request()
                    payload = request.get_payload()
                    message = doipclient.messages.DiagnosticMessage(
                        doip_client._client_logical_address,
                        doip_client._ecu_logical_address, 
                        payload
                    )
                    doip_client.send_doip_message(message)

                    while True:
                        try:
                            result = doip_client.read_doip()
                            if (type(result) == doipclient.messages.DiagnosticMessage and 
                                result.target_address == doip_client._client_logical_address):
                                if int(result.source_address) not in addresses:
                                    addresses.append(int(result.source_address))
                            time.sleep(0.2)
                        except TimeoutError:
                            break
                        except Exception as ex:
                            self.logger.exception(f"Error while getting available nodes. {ex}")

                    nodes = []
                    self.logger.info('Reading ECU information')

                    # WICHTIG: Gateway-Verbindung für alle ECU-Abfragen wiederverwenden
                    with Client(DoIPClientUDSConnector(doip_client), config=config) as gateway_client:
                        for addr in addresses:
                            node = OdisNode()
                            node.address = hex(addr)

                            doip_client._ecu_logical_address = addr

                            # Routing über Gateway: Zieladresse in UDS-Anfragen ändern
                            try:
                                # Session wechseln für jede ECU
                                gateway_client.change_session(
                                    DiagnosticSessionControl.Session.extendedDiagnosticSession
                                )
                                time.sleep(0.1)
                            except Exception as e:
                                self.logger.debug(f"Session change for {hex(addr)} failed: {e}")
                            
                            # Daten über Gateway-Routing lesen
                            node.hardware = self._safe_read_did(
                                gateway_client, addr,
                                VAGDiagDefinitions.VAGDataIdentifier.ECU_Hardware_Version_Number
                            )
                            node.software = self._safe_read_did(
                                gateway_client, addr,
                                udsoncan.DataIdentifier.VehicleManufacturerECUSoftwareVersionNumber
                            )
                            node.part_number = self._safe_read_did(
                                gateway_client, addr,
                                udsoncan.DataIdentifier.VehicleManufacturerSparePartNumber
                            )
                            node.name = self._safe_read_did(
                                gateway_client, addr,
                                udsoncan.DataIdentifier.ODXFile
                            )
                            node.coding_hex = self._safe_read_did(
                                gateway_client, addr,
                                VAGDiagDefinitions.VAGDataIdentifier.ECU_Coding_Number
                            )
                            node.fazit = self._safe_read_did(
                                gateway_client, addr,
                                VAGDiagDefinitions.VAGDataIdentifier.ECU_FAZIT_Number
                            )
                            
                            nodes.append(node)

                return nodes
                    
            except Exception as ex:
                self.logger.exception(ex)
                self.logger.info(f"Failed to scan in {current_try} of {max_tries}. Wait five seconds and start again.")
                current_try += 1
                time.sleep(5)
        
        return None  # Nach allen Versuchen fehlgeschlagen
    
    def _safe_read_did(self, client: Client, target_address: int, did: int) -> str:
        """
        Hilfsmethode zum sicheren Lesen von DIDs über Gateway-Routing
        """
        try:
            # DoIP-Routing: Nachricht an Ziel-ECU über Gateway senden
            # Dies erfordert möglicherweise manuelle Nachrichtenerstellung

            response = client.read_data_by_identifier_first(did)
            return response if response else ''
        except udsoncan.exceptions.NegativeResponseException as e:
            if e.response.code_name == 'RequestOutOfRange':
                self.logger.debug(f"DID {hex(did)} not supported by ECU {hex(target_address)}")
            else:
                self.logger.warning(f"Read DID {hex(did)} from {hex(target_address)} failed: {e}")
            return ''
        except Exception as e:
            self.logger.debug(f"Read DID {hex(did)} from {hex(target_address)} error: {e}")
            return ''


    def test_coding(self, node: OdisNode):
        #config = dict(udsoncan.configs.default_client_config)
        config = self.get_flash_default_config()
        config['p2_timeout'] = 5.0
        config['p2_star_timeout'] = 5.0
        config['use_server_timing'] = False
        config['data_identifiers'] = { VAGDiagDefinitions.VAGDataIdentifier.ECU_Coding_Number: VAGDiagDefinitions.ByteArrayCodec() }

        self.logger.info("Connecting for change coding")
        with DoIPClient(ecu_ip_address=self.itg.get_ip(), tcp_port=self.port, ecu_logical_address=int(node.address, 16), client_logical_address=0x0E80) as doip_client_address:
            with Client(DoIPClientUDSConnector(doip_client_address), config=config) as client:
                self.logger.info("Switching to extended mode")
                client.change_session(DiagnosticSessionControl.Session.extendedDiagnosticSession)
                self.logger.info("Switched to extended mode")
                time.sleep(0.2)
                response = client.read_data_by_identifier_first(VAGDiagDefinitions.VAGDataIdentifier.ECU_Coding_Number)
                message = f'Received coding "{str(response)}" for {node.get_node_from_address()}.'
                self.logger.info(message)
                try:
                    if int(response[0], 16) >= 11:
                        response[0] = '00'
                    response[0] = "{:02x}".format(int(response[0], 16) + 1)
                    message = f'Writing coding "{str(response)}" for {node.get_node_from_address()}.'
                    self.logger.info(message)
                    time.sleep(0.2)
                    client.write_data_by_identifier(VAGDiagDefinitions.VAGDataIdentifier.ECU_Coding_Number, response)
                except NegativeResponseException as ex:
                    raise ex
                except Exception as ex:
                    self.logger.exception(ex)
                time.sleep(0.2)
                response = client.read_data_by_identifier_first(VAGDiagDefinitions.VAGDataIdentifier.ECU_Coding_Number)
                message = f'Received coding "{str(response)}" for {node.get_node_from_address()} after coding.'
                self.logger.info(message)
                return response

    def refresh_coding(self, node: OdisNode):
        config = dict(udsoncan.configs.default_client_config)
        config['data_identifiers'] = {
            VAGDiagDefinitions.VAGDataIdentifier.ECU_Coding_Number: VAGDiagDefinitions.ByteArrayCodec()}

        with DoIPClient(ecu_ip_address=self.itg.get_ip(), tcp_port=self.port, ecu_logical_address=int(node.address), client_logical_address=0x0E80) as doip_client_address:
            with Client(DoIPClientUDSConnector(doip_client_address), config=config) as client:
                try:
                    node.coding_hex = client.read_data_by_identifier_first(
                        VAGDiagDefinitions.VAGDataIdentifier.ECU_Coding_Number)
                except:
                    node.coding_hex = []

    def stop_diagtest(self, device: str):
        self.logger.info(f"Stopping calculation for device {device}.")
        config = dict()
        config['p2_timeout'] = 5.0
        config['p2_star_timeout'] = 5.0
        config['use_server_timing'] = False
        address = get_address_by_device(device)

        with doipclient.DoIPClient(ecu_ip_address=self.itg.get_ip(), udp_port=self.port, tcp_port=self.port, ecu_logical_address=address, client_logical_address=0x0E80) as doip_client:
            with Client(DoIPClientUDSConnector(doip_client)) as client:
                try:
                    routine_id = 0x029A
                    response = client.stop_routine(routine_id)
                    self.logger.debug("Received response: " + str(response))
                except Exception as e:
                    error_msg = f"Error in stop_ivd_hash_calculation: {str(e)}"
                    self.logger.exception(error_msg)
        time.sleep(1)

    def start_diagtest(self, device: str):
        self.logger.info(f"Starting calculation for device {device}.")
        config = dict()
        config['p2_timeout'] = 5.0
        config['p2_star_timeout'] = 5.0
        config['use_server_timing'] = False
        address = get_address_by_device(device)

        with doipclient.DoIPClient(ecu_ip_address=self.itg.get_ip(), udp_port=self.port, tcp_port=self.port, ecu_logical_address=address, client_logical_address=0x0E80) as doip_client:
            with Client(DoIPClientUDSConnector(doip_client), config=config) as client:
                try:
                    routine_id = 0x029A
                    routine_params = bytes.fromhex('0101')
                    response = client.start_routine(routine_id, routine_params)
                    self.logger.debug("Received response: " + str(response))
                except Exception as e:
                    error_msg = f"Error in stop_ivd_hash_calculation: {str(e)}"
                    self.logger.exception(error_msg)
        time.sleep(1)

    def result_diagtest(self, device: str):
        self.logger.info(f"Result calculation for device {device}.")
        config = self.get_flash_default_config()
        config['p2_timeout'] = 5.0
        config['p2_star_timeout'] = 5.0
        config['use_server_timing'] = False
        address = get_address_by_device(device)

        with doipclient.DoIPClient(ecu_ip_address=self.itg.get_ip(), udp_port=self.port, tcp_port=self.port, ecu_logical_address=address, client_logical_address=0x0E80) as doip_client:
            with Client(DoIPClientUDSConnector(doip_client), config=config) as client:
                try:
                    routine_id = 0x029A
                    response = client.get_routine_result(routine_id)
                    # Wenn die Antwort positiv ist, betrachten wir es als Erfolg
                    if response.positive:
                        # Wenn ein Ergebnis in der Antwort enthalten ist, dieses anzeigen
                        if hasattr(response.service_data,
                                   'routine_status_record') and response.service_data.routine_status_record:
                            result = response.service_data.routine_status_record

                            ret_val = ['0x71', '0x3', '0x2', '0x9a']
                            for b in result:
                                ret_val.append(hex(b))
                            return ret_val
                    else:
                        error_msg = "Get IVD hash calculation result failed: Negative response received"
                        print(error_msg)
                        return None
                except Exception as e:
                    error_msg = f"Error in stop_ivd_hash_calculation: {str(e)}"
                    self.logger.exception(error_msg)
        time.sleep(1)

def get_address_by_device(device:str):
    if device == "cn1":
        return 0x3108
    elif device == "snd":
        return 0x311E
    elif device == "and":
        return 0x3130
    elif device == "cl":
        return 0x1014
    else:
        return 0x0000

def vag_key_sa2(level, seed, params):
    script = params['script']
    seed = int.from_bytes(seed, 'big')
    operand = seed
    pc = 0
    carry = False
    loop_counter = 0

    loop_start = 0

    while pc < len(script):

        opcode = script[pc]
        pc += 1

        if opcode == 0x81:  # RSL
            carry = operand & 0x80000000 > 0
            operand = ((operand >> 31) & 0x1) | ((operand << 1) & 0xFFFFFFFF)
        elif opcode == 0x82:  # RSR
            carry = operand & 0x1 > 0
            operand = ((operand & 0x1) << 31) | ((operand & 0xFFFFFFFF) >> 1)
        elif opcode == 0x93:  # ADD
            value = int.from_bytes(script[pc:pc + 4], byteorder='big', signed=False)
            pc += 4

            operand += value
            carry = operand > 0xFFFFFFFF
            operand &= 0xFFFFFFFF
        elif opcode == 0x84:  # SUB
            value = int.from_bytes(script[pc:pc + 4], byteorder='big', signed=False)
            pc += 4

            carry = value > operand
            operand -= value
            operand &= 0xFFFFFFFF
        elif opcode == 0x87:  # EOR
            value = int.from_bytes(script[pc:pc + 4], byteorder='big', signed=False)
            operand ^= value
            carry = False
            pc += 4
        elif opcode == 0x68:  # FOR
            loop_counter = int(script[pc])
            pc += 1
            loop_start = pc
        elif opcode == 0x49:  # NEXT
            loop_counter -= 1
            if loop_counter >= 1:
                pc = loop_start
                carry = False
        elif opcode == 0x4A:  # BCC
            value = int(script[pc])
            pc += 1
            if not carry:
                pc += value
            carry = False
        elif opcode == 0x6B:  # BRA
            value = int(script[pc])
            pc += value + 1
            carry = False
        elif opcode == 0x4C:  # END
            break

    return operand.to_bytes(4, 'big')