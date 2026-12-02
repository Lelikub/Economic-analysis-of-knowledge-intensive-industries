from .orchestrator import Orchestrator


class Controller:
    def run(self, options):
        manifest = Orchestrator(options).run()
        status = manifest["status"]
        print(f"{status} · {manifest['run_id']} · {options.output}")
        return int(status == "FAIL" or options.strict and status == "PARTIAL")
