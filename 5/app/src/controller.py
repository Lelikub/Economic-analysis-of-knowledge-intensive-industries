from .orchestrator import PipelineOrchestrator

class Controller:
    def execute(self,options):
        status=PipelineOrchestrator(options).run()
        return 1 if status=='FAIL' or (options.strict and status!='PASS') else 0
