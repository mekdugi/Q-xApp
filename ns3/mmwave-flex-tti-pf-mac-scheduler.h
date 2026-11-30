#ifndef SRC_MMWAVE_MODEL_MMWAVE_PF_MAC_SCHEDULER_H_
#define SRC_MMWAVE_MODEL_MMWAVE_PF_MAC_SCHEDULER_H_

#include "mmwave-amc.h"
#include "mmwave-mac-csched-sap.h"
#include "mmwave-mac-sched-sap.h"
#include "mmwave-mac-scheduler.h"
#include "string"

#include <cmath>
#include <functional>
#include <queue>
#include <set>
#include <vector>

namespace ns3
{
namespace mmwave
{
class MmWaveFlexTtiPfMacScheduler : public MmWaveMacScheduler
{
  public:
    void SetUeSchedulingWeight(uint16_t rnti, double weight);

    static void MarkUeHandoverPending(uint16_t cellId, uint16_t rnti);
    static void ClearUeHandoverPending(uint16_t cellId, uint16_t rnti);
    static bool IsUeHandoverPending(uint16_t cellId, uint16_t rnti);
    static std::map<uint16_t, std::set<uint16_t>> s_handoverPendingRntis;

    typedef std::vector<uint8_t> DlHarqProcessesStatus_t;
    typedef std::vector<uint8_t> DlHarqProcessesTimer_t;
    typedef std::vector<DciInfoElementTdma> DlHarqProcessesDciInfoList_t;
    typedef std::vector<std::vector<struct RlcPduInfo>>
        DlHarqRlcPduList_t;

    typedef std::vector<uint8_t> UlHarqProcessesTimer_t;
    typedef std::vector<DciInfoElementTdma> UlHarqProcessesDciInfoList_t;
    typedef std::vector<uint8_t> UlHarqProcessesStatus_t;

    MmWaveFlexTtiPfMacScheduler();

    virtual ~MmWaveFlexTtiPfMacScheduler();
    virtual void DoDispose(void) override;
    static TypeId GetTypeId(void);

    virtual void SetMacSchedSapUser(MmWaveMacSchedSapUser* sap) override;
    virtual void SetMacCschedSapUser(MmWaveMacCschedSapUser* s) override;

    virtual MmWaveMacSchedSapProvider* GetMacSchedSapProvider() override;
    virtual MmWaveMacCschedSapProvider* GetMacCschedSapProvider() override;

    virtual void ConfigureCommonParameters(Ptr<MmWavePhyMacCommon> config) override;

    static bool SortRlcBufferReq(MmWaveMacSchedSapProvider::SchedDlRlcBufferReqParameters i,
                                 MmWaveMacSchedSapProvider::SchedDlRlcBufferReqParameters j);

    void RefreshDlCqiMaps(void);
    void RefreshUlCqiMaps(void);

    void EndTriggerUpdate(void);

    void UpdateDlRlcBufferInfo(uint16_t rnti, uint8_t lcid, uint16_t size);
    void UpdateUlRlcBufferInfo(uint16_t rnti, uint16_t size);

    friend class MmWaveFlexTtiPfMacSchedSapProvider;
    friend class MmWaveFlexTtiPfMacCschedSapProvider;

  private:
    struct UeSchedInfo;

    struct FlowStats
    {
        FlowStats(bool uplink, UeSchedInfo* ueSchedInfo, uint8_t lcid)
            : m_isUplink(uplink),
              m_ueSchedInfo(ueSchedInfo),
              m_lcid(lcid),
              m_arrivalRate(0.0),
              m_grantedRate(0.0),
              m_qci(0),
              m_txQueueHolDelay(0),
              m_reTxQueueHolDelay(0),
              m_probErr(0.0),
              m_deadlineUs(0),
              m_totalBufSize(0),
              m_totalSchedSize(0)
        {
            NS_ASSERT(ueSchedInfo != 0);
        }

        bool m_isUplink;
        UeSchedInfo* m_ueSchedInfo;
        uint8_t m_lcid;
        double m_arrivalRate;
        double m_grantedRate;
        uint8_t m_qci;

        double m_txQueueHolDelay;
        uint32_t m_reTxQueueHolDelay;
        double m_probErr;

        double m_deadlineUs;
        std::list<uint32_t> m_txPacketSizes;
        uint32_t m_totalBufSize;
        std::list<uint32_t> m_retxPacketSizes;
        std::list<double> m_txPacketDelays;
        std::list<double> m_retxPacketDelays;

        std::list<uint32_t> m_schedPacketSizes;
        uint32_t m_totalSchedSize;
    };

    struct UeSchedInfo
    {
        UeSchedInfo()
            : m_rnti(0),
              m_dlMcs(0),
              m_ulMcs(0),
              m_maxDlBufSize(0),
              m_maxUlBufSize(0),
              m_maxDlSymbols(0),
              m_maxUlSymbols(0),
              m_dlSymbols(0),
              m_ulSymbols(0),
              m_dlSymbolsRetx(0),
              m_ulSymbolsRetx(0),
              m_dlTbSize(0),
              m_ulTbSize(0),
              m_dlAllocDone(false),
              m_ulAllocDone(false),
              m_avgTputDl(0.0),
              m_avgTputUl(0.0),
              m_currTputDl(0.0),
              m_currTputUl(0.0),
              m_totBufDl(0),
              m_totBufUl(0),
              m_allocUlLast(false),
              m_qosWeight(1.0),
              m_qosDlCredit(0.0)
        {
        }

        UeSchedInfo(uint16_t rnti)
            : m_rnti(rnti),
              m_dlMcs(0),
              m_ulMcs(0),
              m_maxDlBufSize(0),
              m_maxUlBufSize(0),
              m_maxDlSymbols(0),
              m_maxUlSymbols(0),
              m_dlSymbols(0),
              m_ulSymbols(0),
              m_dlSymbolsRetx(0),
              m_ulSymbolsRetx(0),
              m_dlTbSize(0),
              m_ulTbSize(0),
              m_dlAllocDone(false),
              m_ulAllocDone(false),
              m_avgTputDl(0.0),
              m_avgTputUl(0.0),
              m_currTputDl(0.0),
              m_currTputUl(0.0),
              m_totBufDl(0),
              m_totBufUl(0),
              m_allocUlLast(false),
              m_qosWeight(1.0),
              m_qosDlCredit(0.0)
        {
        }

        uint16_t m_rnti;
        uint8_t m_dlMcs;
        uint8_t m_ulMcs;
        uint32_t m_maxDlBufSize;
        uint32_t m_maxUlBufSize;
        uint8_t m_maxDlSymbols;
        uint8_t m_maxUlSymbols;
        uint8_t m_dlSymbols;
        uint8_t m_ulSymbols;
        uint8_t m_dlSymbolsRetx;
        uint8_t m_ulSymbolsRetx;
        uint32_t m_dlTbSize;
        uint32_t m_ulTbSize;
        std::vector<struct RlcPduInfo> m_rlcPduInfo;
        bool m_dlAllocDone;
        bool m_ulAllocDone;
        std::vector<FlowStats> m_flowStatsDl;
        std::vector<FlowStats> m_flowStatsUl;
        double m_avgTputDl;
        double m_avgTputUl;
        double m_currTputDl;
        double m_currTputUl;
        uint32_t m_totBufDl;
        uint32_t m_totBufUl;
        bool m_allocUlLast;
        double m_qosWeight;
        double m_qosDlCredit;
    };

    static bool CompareUeWeightsPf(UeSchedInfo* lue, UeSchedInfo* rue)
    {
        bool qosCreditActive =
            (lue->m_qosWeight != 1.0 || rue->m_qosWeight != 1.0 ||
             std::abs(lue->m_qosDlCredit) > 1e-6 ||
             std::abs(rue->m_qosDlCredit) > 1e-6);

        if (qosCreditActive &&
            std::abs(lue->m_qosDlCredit - rue->m_qosDlCredit) > 1e-6) {
            return lue->m_qosDlCredit > rue->m_qosDlCredit;
        }

        double lPfMetric = std::max(lue->m_currTputDl, lue->m_currTputUl) /
                           std::max(1E-9, (lue->m_avgTputDl + lue->m_avgTputUl));
        double rPfMetric = std::max(rue->m_currTputDl, rue->m_currTputUl) /
                           std::max(1E-9, (rue->m_avgTputDl + rue->m_avgTputUl));
        if (lPfMetric != rPfMetric)
        {
            return lPfMetric > rPfMetric;
        }

        return lue->m_rnti < rue->m_rnti;
    }

    unsigned CalcMinTbSizeNumSym(unsigned mcs, unsigned bufSize, unsigned& tbSize);

    uint32_t BsrId2BufferSize(uint8_t val)
    {
        NS_ABORT_MSG_UNLESS(val < 64, "val = " << val << " is out of range");
        return BufferSizeLevelBsrTable[val];
    }

    uint8_t BufferSize2BsrId(uint32_t val)
    {
        int index = 0;
        if (BufferSizeLevelBsrTable[63] < val)
        {
            index = 63;
        }
        else
        {
            while (BufferSizeLevelBsrTable[index] < val)
            {
                NS_ASSERT(index < 64);
                index++;
            }
        }

        return (index);
    }

    uint8_t UpdateDlHarqProcessId(uint16_t rnti);
    uint8_t UpdateUlHarqProcessId(uint16_t rnti);

    void DoCschedCellConfigReq(
        const struct MmWaveMacCschedSapProvider::CschedCellConfigReqParameters& params);

    void DoCschedUeConfigReq(
        const struct MmWaveMacCschedSapProvider::CschedUeConfigReqParameters& params);

    void DoCschedLcConfigReq(
        const struct MmWaveMacCschedSapProvider::CschedLcConfigReqParameters& params);

    void DoCschedLcReleaseReq(
        const struct MmWaveMacCschedSapProvider::CschedLcReleaseReqParameters& params);

    void DoCschedUeReleaseReq(
        const struct MmWaveMacCschedSapProvider::CschedUeReleaseReqParameters& params);

    void DoSchedDlRlcBufferReq(
        const struct MmWaveMacSchedSapProvider::SchedDlRlcBufferReqParameters& params);

    void DoSchedDlCqiInfoReq(
        const MmWaveMacSchedSapProvider::SchedDlCqiInfoReqParameters& params);

    void DoSchedUlCqiInfoReq(
        const struct MmWaveMacSchedSapProvider::SchedUlCqiInfoReqParameters& params);

    void DoSchedUlMacCtrlInfoReq(
        const struct MmWaveMacSchedSapProvider::SchedUlMacCtrlInfoReqParameters& params);

    void DoSchedTriggerReq(
        const struct MmWaveMacSchedSapProvider::SchedTriggerReqParameters& params);

    bool DoSchedDlTriggerReq(
        const struct MmWaveMacSchedSapProvider::SchedTriggerReqParameters& params,
        MmWaveMacSchedSapUser::SchedConfigIndParameters& ret,
        uint32_t frameNum,
        unsigned int sfNum,
        unsigned int islot);

    bool DoSchedUlTriggerReq(
        const struct MmWaveMacSchedSapProvider::SchedTriggerReqParameters& params,
        MmWaveMacSchedSapUser::SchedConfigIndParameters& ret,
        uint32_t frameNum,
        unsigned int sfNum,
        unsigned int islot);

    void DoSchedSetMcs(int mcs);

    void RefreshHarqProcesses();

    Ptr<MmWaveAmc> m_amc;

    std::list<MmWaveMacSchedSapProvider::SchedDlRlcBufferReqParameters> m_rlcBufferReq;

    std::map<uint16_t, uint8_t> m_wbCqiRxed;

    std::map<uint16_t, uint32_t> m_wbCqiTimers;

    uint32_t m_cqiTimersThreshold;

    struct UlCqiMapElem
    {
        UlCqiMapElem(std::vector<double> ulCqi, uint8_t nSym, uint32_t tbs)
            : m_ueUlCqi(ulCqi),
              m_numSym(nSym),
              m_tbSize(tbs)
        {
        }

        std::vector<double> m_ueUlCqi;
        uint8_t m_numSym;
        uint32_t m_tbSize;
    };

    std::map<uint16_t, struct UlCqiMapElem> m_ueUlCqi;

    std::map<uint16_t, uint32_t> m_ueCqiTimers;

    std::map<uint16_t, uint32_t> m_ceBsrRxed;

    uint16_t m_nextRnti;
    uint64_t m_nextRntiDl;
    uint64_t m_nextRntiUl;

    uint32_t m_frameNo;
    uint8_t m_tbUid;
    uint32_t m_numChunks;
    uint32_t m_numDataSymbols;

    MmWaveMacSchedSapProvider* m_macSchedSapProvider;
    MmWaveMacSchedSapUser* m_macSchedSapUser;
    MmWaveMacCschedSapUser* m_macCschedSapUser;
    MmWaveMacCschedSapProvider* m_macCschedSapProvider;

    MmWaveMacCschedSapProvider::CschedCellConfigReqParameters m_cschedCellConfig;

    struct AllocMapElem
    {
        AllocMapElem(std::vector<uint16_t> rntiMap, uint8_t nSym, uint32_t tbs)
            : m_rntiPerChunk(rntiMap),
              m_numSym(nSym),
              m_tbSize(tbs)
        {
        }

        std::vector<uint16_t> m_rntiPerChunk;
        uint8_t m_numSym;
        uint32_t m_tbSize;
    };

    std::map<uint64_t, struct AllocMapElem> m_ulAllocationMap;

    bool m_harqOn;
    uint8_t m_numHarqProcess;
    uint8_t m_harqTimeout;

    std::map<uint16_t, uint8_t> m_dlHarqCurrentProcessId;

    std::map<uint16_t, DlHarqProcessesStatus_t> m_dlHarqProcessesStatus;
    std::map<uint16_t, DlHarqProcessesTimer_t> m_dlHarqProcessesTimer;
    std::map<uint16_t, DlHarqProcessesDciInfoList_t> m_dlHarqProcessesDciInfoMap;
    std::map<uint16_t, DlHarqRlcPduList_t> m_dlHarqProcessesRlcPduMap;
    std::vector<DlHarqInfo> m_dlHarqInfoList;
    std::vector<UlHarqInfo> m_ulHarqInfoList;

    std::map<uint16_t, uint8_t> m_ulHarqCurrentProcessId;

    std::map<uint16_t, UlHarqProcessesStatus_t> m_ulHarqProcessesStatus;
    std::map<uint16_t, UlHarqProcessesTimer_t> m_ulHarqProcessesTimer;
    std::map<uint16_t, UlHarqProcessesDciInfoList_t> m_ulHarqProcessesDciInfoMap;

    std::list<struct SlotAllocInfo> m_ulSfAllocInfo;

    static const unsigned m_macHdrSize;
    static const unsigned m_subHdrSize;
    static const unsigned m_rlcHdrSize;

    double m_berDl;
    double m_lastDiagTime = 0.0;

    bool m_fixedMcsDl;
    bool m_fixedMcsUl;
    uint8_t m_mcsDefaultDl;
    uint8_t m_mcsDefaultUl;
    bool m_dlOnly;
    bool m_ulOnly;

    std::map<uint16_t, UeSchedInfo> m_ueSchedInfoMap;
    std::map<uint16_t, double> m_ueSchedulingWeight;
    std::vector<UeSchedInfo*> m_ueSchedInfoHeap;

    bool m_fixedTti;
    uint8_t m_symPerSlot;

    double m_timeWindow;

    std::vector<UeSchedInfo*> m_ueStatHeap;
};

}

}

#endif
