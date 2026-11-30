/*
 * Copyright (c) 2010 TELEMATICS LAB, DEE - Politecnico di Bari
 *
 * This program is free software; you can redistribute it and/or modify
 * it under the terms of the GNU General Public License version 2 as
 * published by the Free Software Foundation;
 *
 * This program is distributed in the hope that it will be useful,
 * but WITHOUT ANY WARRANTY; without even the implied warranty of
 * MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
 * GNU General Public License for more details.
 *
 * You should have received a copy of the GNU General Public License
 * along with this program; if not, write to the Free Software
 * Foundation, Inc., 59 Temple Place, Suite 330, Boston, MA  02111-1307  USA
 *
 * Author: Giuseppe Piro  <g.piro@poliba.it>
 * Author: Marco Miozzo <marco.miozzo@cttc.es> : Update to FF API Architecture
 * Author: Danilo Abrignani <danilo.abrignani@unibo.it> : Integrated with new architecture - GSoC
 * 2015 - Carrier Aggregation
 */

#ifndef LTE_ENB_NET_DEVICE_H
#define LTE_ENB_NET_DEVICE_H

#include "ns3/component-carrier-enb.h"
#include "ns3/event-id.h"
#include "ns3/lte-net-device.h"
#include "ns3/lte-phy.h"
#include "ns3/mac48-address.h"
#include "ns3/nstime.h"
#include "ns3/traced-callback.h"

#include <deque>
#include <map>
#include <mutex>
#include <utility>
#include <ns3/oran-interface.h>
#include "ns3/mmwave-bearer-stats-calculator.h"

namespace ns3
{
    class Packet;

    class PacketBurst;

    class Node;

    class LtePhy;

    class LteEnbPhy;

    class LteEnbMac;

    class LteEnbRrc;

    class FfMacScheduler;

    class LteHandoverAlgorithm;

    class LteAnr;

    class LteFfrAlgorithm;

    class LteEnbComponentCarrierManager;

    class LteEnbNetDevice : public LteNetDevice {
    public:

        static TypeId GetTypeId(void);

        LteEnbNetDevice();

        virtual ~LteEnbNetDevice(void);

        virtual void DoDispose(void);

        virtual bool Send(Ptr<Packet> packet, const Address &dest, uint16_t protocolNumber);

        Ptr<LteEnbMac> GetMac(void) const;

        Ptr<LteEnbMac> GetMac(uint8_t index);

        Ptr<LteEnbPhy> GetPhy(void) const;

        Ptr<LteEnbPhy> GetPhy(uint8_t index);

        Ptr<LteEnbRrc> GetRrc() const;

        Ptr<LteEnbComponentCarrierManager> GetComponentCarrierManager() const;

        uint16_t GetCellId() const;

        bool HasCellId(uint16_t cellId) const;

        uint8_t GetUlBandwidth() const;

        void SetUlBandwidth(uint8_t bw);

        uint8_t GetDlBandwidth() const;

        void SetDlBandwidth(uint8_t bw);

        uint32_t GetDlEarfcn() const;

        void SetDlEarfcn(uint32_t earfcn);

        uint32_t GetUlEarfcn() const;

        void SetUlEarfcn(uint32_t earfcn);

        uint32_t GetCsgId() const;

        void SetCsgId(uint32_t csgId);

        bool GetCsgIndication() const;

        void SetCsgIndication(bool csgIndication);

        void SetCcMap(std::map <uint8_t, Ptr<ComponentCarrierEnb>> ccm);

        std::map <uint8_t, Ptr<ComponentCarrierEnb>> GetCcMap(void);

        void SetE2Termination(Ptr<E2Termination> e2term);

        Ptr<E2Termination> GetE2Termination() const;

        void BuildAndSendReportMessage(E2Termination::RicSubscriptionRequest_rval_s params);

        void KpmSubscriptionCallback(E2AP_PDU_t *sub_req_pdu);

        void ControlMessageReceivedCallback(E2AP_PDU_t *sub_req_pdu);

        void SetStartTime(uint64_t);

        void stopSendingAndCancelSchedule();

    protected:

        virtual void DoInitialize(void);

    private:

        bool m_stopSendingMessages;
        bool m_isConstructed;
        bool m_isConfigured;

        void UpdateConfig();

        Ptr<KpmIndicationHeader> BuildRicIndicationHeader(std::string plmId, std::string gnbId, uint16_t nrCellId);

        Ptr<KpmIndicationMessage> BuildRicIndicationMessageCuUp(std::string plmId);

        Ptr<KpmIndicationMessage> BuildRicIndicationMessageCuCp(std::string plmId);

        std::string GetImsiString(uint64_t imsi);

        void ReadControlFile();

        struct PendingHandoverRequest
        {
            uint64_t imsi;
            uint16_t targetCellId;
        };

        void EnqueuePendingHandover(uint64_t imsi, uint16_t targetCellId);
        void ProcessPendingHandoverRequests();

        std::deque<PendingHandoverRequest> m_pendingHoRequests;
        std::mutex m_pendingHoMutex;

        Ptr<LteEnbRrc> m_rrc;

        Ptr<LteHandoverAlgorithm> m_handoverAlgorithm;

        Ptr<LteAnr> m_anr;

        Ptr<LteFfrAlgorithm> m_ffrAlgorithm;

        uint16_t m_cellId;

        uint8_t m_dlBandwidth;
        uint8_t m_ulBandwidth;

        uint32_t m_dlEarfcn;
        uint32_t m_ulEarfcn;

        uint16_t m_csgId;
        bool m_csgIndication;

        std::map <uint8_t, Ptr<ComponentCarrierEnb>> m_ccMap;

        Ptr<LteEnbComponentCarrierManager> m_componentCarrierManager;

        Ptr<E2Termination> m_e2term;
        Ptr<mmwave::MmWaveBearerStatsCalculator> m_e2PdcpStatsCalculator;
        Ptr<mmwave::MmWaveBearerStatsCalculator> m_e2RlcStatsCalculator;

        double m_e2Periodicity;

        bool m_sendCuUp;
        bool m_sendCuCp;
        uint64_t m_startTime;
        bool m_isReportingEnabled;

        double rc_e2_func_id;
        double e2_func_id;
        bool m_reducedPmValues;
        bool m_forceE2FileLogging;
        bool m_e2andlog;
        std::string m_cuUpFileName;
        std::string m_cuCpFileName;

        std::string m_controlFilename;
        int m_lastValidTimestamp{0};

    };

}

#endif
