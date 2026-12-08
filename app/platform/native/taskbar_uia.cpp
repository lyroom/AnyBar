#include <windows.h>
#include <ole2.h>
#include <uiautomation.h>
#include <stdlib.h>

#pragma comment(lib, "ole32.lib")
#pragma comment(lib, "oleaut32.lib")

namespace {

IUIAutomationCondition* create_classname_cond(IUIAutomation* pAutomation, const wchar_t* clsName) {
    VARIANT var;
    VariantInit(&var);
    var.vt = VT_BSTR;
    var.bstrVal = SysAllocString(clsName);
    if (!var.bstrVal) {
        return NULL;
    }
    IUIAutomationCondition* pCond = NULL;
    HRESULT hr = pAutomation->CreatePropertyCondition(UIA_ClassNamePropertyId, var, &pCond);
    VariantClear(&var);
    return (SUCCEEDED(hr) && pCond) ? pCond : NULL;
}

IUIAutomationCondition* create_taskbar_filter_cond(IUIAutomation* pAutomation) {
    IUIAutomationCondition* pCondBtn = create_classname_cond(pAutomation, L"Taskbar.TaskListButtonAutomationPeer");
    IUIAutomationCondition* pCondTray = create_classname_cond(pAutomation, L"TrayNotifyWnd");
    IUIAutomationCondition* pCondRebar = create_classname_cond(pAutomation, L"ReBarWindow32");
    IUIAutomationCondition* pOr12 = NULL;
    IUIAutomationCondition* pFinal = NULL;

    if (pCondBtn && pCondTray && pCondRebar) {
        if (SUCCEEDED(pAutomation->CreateOrCondition(pCondBtn, pCondTray, &pOr12)) && pOr12) {
            pAutomation->CreateOrCondition(pOr12, pCondRebar, &pFinal);
        }
    }

    if (pOr12) pOr12->Release();
    if (pCondBtn) pCondBtn->Release();
    if (pCondTray) pCondTray->Release();
    if (pCondRebar) pCondRebar->Release();
    return pFinal;
}

} // namespace

extern "C" {

/**
 * 查询任务栏内运行图标的最右侧边缘坐标（毫秒级原生 UIA 实现，0 额外子进程）
 *
 * 使用 OrCondition 仅过滤 3 类目标控件，并结合 IUIAutomationCacheRequest +
 * FindAllBuildCache 一次性跨进程批量缓存 ClassName 与 BoundingRectangle，
 * 避免全树 TrueCondition 遍历及逐元素跨进程 COM RPC 对 explorer.exe 施加压力。
 *
 * @param tray_left_phys Python 传入的物理托盘左边缘坐标
 * @param rebar_right_phys Python 传入的物理 ReBar 右边缘坐标
 * @return 换算后的图标最右侧物理坐标，若失败返回 0
 */
__declspec(dllexport) int find_icon_right_edge_native(int tray_left_phys, int rebar_right_phys) {
    HRESULT hr_co = CoInitializeEx(NULL, COINIT_MULTITHREADED);
    bool need_uninit = SUCCEEDED(hr_co);

    IUIAutomation* pAutomation = NULL;
    HRESULT hr = CoCreateInstance(
        CLSID_CUIAutomation,
        NULL,
        CLSCTX_INPROC_SERVER,
        IID_IUIAutomation,
        (void**)&pAutomation
    );

    if (FAILED(hr) || !pAutomation) {
        if (need_uninit) CoUninitialize();
        return 0;
    }

    // 1. 优先通过句柄极速获取任务栏 UIA 元素
    IUIAutomationElement* pTrayElem = NULL;
    HWND hwndTaskbar = FindWindowW(L"Shell_TrayWnd", NULL);
    if (hwndTaskbar) {
        pAutomation->ElementFromHandle((UIA_HWND)hwndTaskbar, &pTrayElem);
    }

    // 2. 若 FindWindowW 未取到，通过 RootElement 回退查找
    if (!pTrayElem) {
        IUIAutomationElement* pRoot = NULL;
        if (SUCCEEDED(pAutomation->GetRootElement(&pRoot)) && pRoot) {
            IUIAutomationCondition* pCond = create_classname_cond(pAutomation, L"Shell_TrayWnd");
            if (pCond) {
                pRoot->FindFirst(TreeScope_Children, pCond, &pTrayElem);
                pCond->Release();
            }
            pRoot->Release();
        }
    }

    if (!pTrayElem) {
        pAutomation->Release();
        if (need_uninit) CoUninitialize();
        return 0;
    }

    RECT tbr = {0};
    pTrayElem->get_CurrentBoundingRectangle(&tbr);

    // 3. 构造三目标类名 OrCondition（失败时优雅降级为 TrueCondition）
    IUIAutomationCondition* pSearchCond = create_taskbar_filter_cond(pAutomation);
    if (!pSearchCond) {
        hr = pAutomation->CreateTrueCondition(&pSearchCond);
        if (FAILED(hr) || !pSearchCond) {
            pTrayElem->Release();
            pAutomation->Release();
            if (need_uninit) CoUninitialize();
            return 0;
        }
    }

    // 4. 批量预取 ClassName + BoundingRectangle，单次跨进程 RPC 完成读取
    IUIAutomationCacheRequest* pCacheReq = NULL;
    bool use_cache = false;
    if (SUCCEEDED(pAutomation->CreateCacheRequest(&pCacheReq)) && pCacheReq) {
        if (SUCCEEDED(pCacheReq->AddProperty(UIA_ClassNamePropertyId))
            && SUCCEEDED(pCacheReq->AddProperty(UIA_BoundingRectanglePropertyId))
            && SUCCEEDED(pCacheReq->put_TreeScope(TreeScope_Element))) {
            use_cache = true;
        } else {
            pCacheReq->Release();
            pCacheReq = NULL;
        }
    }

    IUIAutomationElementArray* pElemArray = NULL;
    if (use_cache && pCacheReq) {
        hr = pTrayElem->FindAllBuildCache(TreeScope_Descendants, pSearchCond, pCacheReq, &pElemArray);
        pCacheReq->Release();
        pCacheReq = NULL;
    } else {
        hr = pTrayElem->FindAll(TreeScope_Descendants, pSearchCond, &pElemArray);
    }
    pSearchCond->Release();

    double ir = 0.0;
    double tl = 0.0;
    double rr = 0.0;

    if (SUCCEEDED(hr) && pElemArray) {
        int count = 0;
        pElemArray->get_Length(&count);
        for (int i = 0; i < count; ++i) {
            IUIAutomationElement* pElem = NULL;
            if (SUCCEEDED(pElemArray->GetElement(i, &pElem)) && pElem) {
                BSTR bstrClass = NULL;
                RECT r = {0};
                if (use_cache) {
                    pElem->get_CachedClassName(&bstrClass);
                    pElem->get_CachedBoundingRectangle(&r);
                } else {
                    pElem->get_CurrentClassName(&bstrClass);
                    pElem->get_CurrentBoundingRectangle(&r);
                }

                if (bstrClass) {
                    if (wcscmp(bstrClass, L"Taskbar.TaskListButtonAutomationPeer") == 0) {
                        if (r.left < r.right && r.top >= tbr.top - 2 && r.bottom <= tbr.bottom + 2) {
                            if ((double)r.right > ir) {
                                ir = (double)r.right;
                            }
                        }
                    } else if (wcscmp(bstrClass, L"TrayNotifyWnd") == 0) {
                        if (r.left < r.right) {
                            tl = (double)r.left;
                        }
                    } else if (wcscmp(bstrClass, L"ReBarWindow32") == 0) {
                        if (r.left < r.right) {
                            rr = (double)r.right;
                        }
                    }
                    SysFreeString(bstrClass);
                }
                pElem->Release();
            }
        }
        pElemArray->Release();
    }

    pTrayElem->Release();
    pAutomation->Release();
    if (need_uninit) CoUninitialize();

    if (ir <= 0.0) {
        return 0;
    }

    if (tl > 0.0 && rr > 0.0 && tray_left_phys > rebar_right_phys && (tl - rr) > 0.0) {
        double scale = (tl - rr) / (double)(tray_left_phys - rebar_right_phys);
        return (int)(rebar_right_phys + (ir - rr) / scale);
    }
    if (tl > 0.0 && tray_left_phys > 0) {
        return (int)(ir * (double)tray_left_phys / tl);
    }

    return 0;
}

} // extern "C"
