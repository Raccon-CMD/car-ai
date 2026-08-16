import RequestService from '../httpRequest';

const ESCORT_AGENT_BASE_URL = process.env.VUE_APP_ESCORT_AGENT_BASE_URL || '/escort-agent';

export default {
  getWorkflow(callback, failCallback) {
    RequestService.sendRequest()
      .url(`${ESCORT_AGENT_BASE_URL}/admin/workflow`)
      .method('GET')
      .success((res) => {
        RequestService.clearRequestTime();
        callback(res);
      })
      .fail((err) => {
        if (failCallback) {
          failCallback(err);
        }
      })
      .networkFail(() => {
        RequestService.reAjaxFun(() => {
          this.getWorkflow(callback, failCallback);
        });
      })
      .send();
  },

  updateWorkflow(config, callback, failCallback) {
    RequestService.sendRequest()
      .url(`${ESCORT_AGENT_BASE_URL}/admin/workflow`)
      .method('PUT')
      .data({ config })
      .success((res) => {
        RequestService.clearRequestTime();
        callback(res);
      })
      .fail((err) => {
        if (failCallback) {
          failCallback(err);
        }
      })
      .networkFail(() => {
        RequestService.reAjaxFun(() => {
          this.updateWorkflow(config, callback, failCallback);
        });
      })
      .send();
  },

  resetWorkflow(callback, failCallback) {
    RequestService.sendRequest()
      .url(`${ESCORT_AGENT_BASE_URL}/admin/workflow/reset`)
      .method('POST')
      .success((res) => {
        RequestService.clearRequestTime();
        callback(res);
      })
      .fail((err) => {
        if (failCallback) {
          failCallback(err);
        }
      })
      .networkFail(() => {
        RequestService.reAjaxFun(() => {
          this.resetWorkflow(callback, failCallback);
        });
      })
      .send();
  },

  previewWorkflow(payload, callback, failCallback) {
    RequestService.sendRequest()
      .url(`${ESCORT_AGENT_BASE_URL}/admin/workflow/preview`)
      .method('POST')
      .data(payload)
      .success((res) => {
        RequestService.clearRequestTime();
        callback(res);
      })
      .fail((err) => {
        if (failCallback) {
          failCallback(err);
        }
      })
      .networkFail(() => {
        RequestService.reAjaxFun(() => {
          this.previewWorkflow(payload, callback, failCallback);
        });
      })
      .send();
  },

  getWorkflowTraces(params, callback, failCallback) {
    RequestService.sendRequest()
      .url(`${ESCORT_AGENT_BASE_URL}/admin/workflow/traces`)
      .method('GET')
      .data(params)
      .success((res) => {
        RequestService.clearRequestTime();
        callback(res);
      })
      .fail((err) => {
        if (failCallback) {
          failCallback(err);
        }
      })
      .networkFail(() => {
        RequestService.reAjaxFun(() => {
          this.getWorkflowTraces(params, callback, failCallback);
        });
      })
      .send();
  },

  getWorkflowTrace(traceId, callback, failCallback) {
    RequestService.sendRequest()
      .url(`${ESCORT_AGENT_BASE_URL}/admin/workflow/traces/${traceId}`)
      .method('GET')
      .success((res) => {
        RequestService.clearRequestTime();
        callback(res);
      })
      .fail((err) => {
        if (failCallback) {
          failCallback(err);
        }
      })
      .networkFail(() => {
        RequestService.reAjaxFun(() => {
          this.getWorkflowTrace(traceId, callback, failCallback);
        });
      })
      .send();
  },
};
