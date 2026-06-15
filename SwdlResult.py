from datetime import datetime
from importlib.resources import is_resource

from Application import Application
from Model.EnumCollection import InstallationType, ExecutionType
from Model.SwdlLogger import LoggerLoader
from Model.Jenkins import Jenkins

class SwdlResult:
    def __init__(self):
        self.testrun = "0"
        self.software_base = ""
        self.software_target = ""
        self.software_result = ""
        self.is_equalize = False
        self.is_downgrade = False
        self.error_code = 0
        self.error_message = ""
        self.duration = 0
        self.hardware = ""
        self.trace_path = ""
        self.timestamp = datetime.now()

    def is_equalgrade(self):
        return self.software_base == self.software_target

    def is_success(self):
        return self.error_code == 0

    def refresh_timestamp(self):
        self.timestamp = datetime.now()

    def get_result_line(self) -> str:
        text = self.testrun + ";"
        text += self.hardware + ";"
        text += self.software_target + ";"
        text += self.software_base + ";"
        text += self.software_result + ";"

        if self.is_downgrade:
            text += "Downgrade"
        elif self.is_equalize:
            text += "Equalize"
        elif self.is_equalgrade():
            text += "Equalgrade"
        else:
            text += "Upgrade"
        text += ";"

        if self.is_success():
            text += "True"
        else:
            text += "False"
        text += ";"
        text += str(self.error_code) + ";"
        text += self.error_message + ";"
        text += str(self.duration) + ";"

        path = self.trace_path
        if Application.ExecutionType == ExecutionType.Jenkins:
            path = Jenkins.jenkins_to_test_network(path)
        text += path + ";"

        text += self.timestamp.strftime("%d.%m.%Y, %H:%M:%S") + "\n"
        return text

    @staticmethod
    def load_result_csv(path = ""):
        logger = LoggerLoader().get_logger()
        swdl_results = []

        logger.info("Loading file from " + Jenkins.jenkins_to_test_network(path))
        with open(path) as csv:
            for line in csv:
                try:
                    line_array = line.split(';')
                    if line_array[0] == "Testrun":
                        continue
                    result = SwdlResult()
                    swdl_results.append(result)
                    result.testrun = line_array[0]
                    result.hardware = line_array[1]
                    result.software_target = line_array[2]
                    result.software_base = line_array[3]
                    result.software_result = line_array[4]
                    installation_type = line_array[5]
                    if installation_type == "Downgrade":
                        result.is_downgrade = True
                    elif installation_type == "Equalize":
                        result.is_equalize = True
                    #line_array[6] is successful => redundant
                    result.error_code = line_array[7]
                    result.error_message = line_array[8]
                    time = datetime.strptime(line_array[9].split(".")[0], "%H:%M:%S")
                    total = time.hour * 3600 + time.minute * 60 + time.second
                    result.duration = total
                    result.trace_path = line_array[10]
                    result.timestamp = line_array[11]
                except Exception as err:
                    logger.exception(err)

        logger.info("Loaded " + str(len(swdl_results)) + " lines from csv.")
        return swdl_results