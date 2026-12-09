from .orchestrator import Orchestrator


class Controller:
    def run(self, args):
        manifest = Orchestrator().run(args.data,args.template,args.output.resolve(),args.strict)
        print(f'{manifest["status"]} | {manifest["run_id"]} | {manifest["output"]}')
        for blocker in manifest["blockers"]:
            print(blocker)
        return int(manifest["status"] in {"BLOCKED","FAIL"} or args.strict and manifest["status"] == "PARTIAL")
