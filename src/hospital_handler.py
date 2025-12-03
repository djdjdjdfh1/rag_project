"""
병원/지도 질문 처리 모듈 (타입 B)
CSV 데이터 조회 → Kakao Map API 활용 → 지도 시각화
"""
import pandas as pd
import json
from typing import Dict, List, Any, Optional
from datetime import datetime
from pathlib import Path
import requests


class HospitalHandler:
    """병원 정보 처리 핸들러"""
    
    def __init__(self, hospital_csv_path: str = "data/raw/hospital/서울시_동물병원_인허가_정보.csv"):
        """
        Args:
            hospital_csv_path: 병원 정보 CSV 파일 경로
        """
        self.hospital_csv_path = hospital_csv_path
        self.hospitals_df = None
        self.kakao_api_key = None
        
        # CSV 로드
        self._load_hospital_data()
    
    def _load_hospital_data(self):
        """CSV 파일에서 병원 데이터 로드"""
        try:
            self.hospitals_df = pd.read_csv(
                self.hospital_csv_path,
                encoding='utf-8'
            )
            print(f"✓ 병원 데이터 로드 완료: {len(self.hospitals_df)}개 병원")
        except Exception as e:
            print(f"병원 데이터 로드 실패: {e}")
            self.hospitals_df = pd.DataFrame()
    
    def _extract_location_from_address(self, address: str) -> Dict[str, str]:
        """
        주소에서 지역 정보 추출
        
        Args:
            address: 주소 문자열
            
        Returns:
            {'district': '강남구', 'dong': '삼성동', ...}
        """
        parts = address.split()
        result = {'address': address}
        
        if len(parts) > 0:
            result['district'] = parts[0]  # 구
        if len(parts) > 1:
            result['dong'] = parts[1]  # 동
        
        return result
    
    def search_by_location(self, location: str, radius_km: float = 2.0) -> List[Dict[str, Any]]:
        """
        위치 기반 병원 검색
        
        Args:
            location: 검색 위치 (예: "강남구", "삼성동")
            radius_km: 검색 반경 (km)
            
        Returns:
            병원 정보 리스트
        """
        if self.hospitals_df is None or len(self.hospitals_df) == 0:
            return []
        
        # 주소 컬럼 찾기
        address_columns = [col for col in self.hospitals_df.columns 
                          if '주소' in col or '소재' in col or '위치' in col]
        
        if not address_columns:
            return []
        
        address_col = address_columns[0]
        
        # 위치 기반 필터링
        filtered_df = self.hospitals_df[
            self.hospitals_df[address_col].str.contains(location, na=False, case=False)
        ]
        
        hospitals = []
        for idx, row in filtered_df.iterrows():
            hospital = {
                'name': row.get('사업장명', row.get('병원명', 'Unknown')),
                'address': row.get(address_col, 'Unknown'),
                'phone': row.get('전화번호', 'Unknown'),
                'district': location,
                'status': row.get('허가상태', 'Unknown'),
                'business_type': row.get('영업형태', 'Unknown'),
                'original_data': dict(row)
            }
            hospitals.append(hospital)
        
        return hospitals
    
    def search_by_name(self, hospital_name: str) -> List[Dict[str, Any]]:
        """
        병원명으로 검색
        
        Args:
            hospital_name: 병원명 또는 부분명
            
        Returns:
            병원 정보 리스트
        """
        if self.hospitals_df is None or len(self.hospitals_df) == 0:
            return []
        
        # 병원명 컬럼 찾기
        name_columns = [col for col in self.hospitals_df.columns 
                       if '사업장' in col or '병원' in col or '명' in col]
        
        if not name_columns:
            return []
        
        name_col = name_columns[0]
        
        # 병원명 기반 필터링
        filtered_df = self.hospitals_df[
            self.hospitals_df[name_col].str.contains(hospital_name, na=False, case=False)
        ]
        
        hospitals = []
        for idx, row in filtered_df.iterrows():
            address_col = [col for col in self.hospitals_df.columns 
                          if '주소' in col or '소재' in col][0]
            
            hospital = {
                'name': row.get(name_col, 'Unknown'),
                'address': row.get(address_col, 'Unknown'),
                'phone': row.get('전화번호', 'Unknown'),
                'status': row.get('허가상태', 'Unknown'),
                'business_type': row.get('영업형태', 'Unknown'),
                'original_data': dict(row)
            }
            hospitals.append(hospital)
        
        return hospitals
    
    def get_nearby_hospitals(self, district: str, limit: int = 10) -> List[Dict[str, Any]]:
        """
        특정 구의 동물병원 목록 조회
        
        Args:
            district: 구명 (예: "강남구")
            limit: 반환 개수 제한
            
        Returns:
            병원 정보 리스트
        """
        hospitals = self.search_by_location(district)
        return hospitals[:limit]
    
    def get_statistics(self) -> Dict[str, Any]:
        """
        병원 데이터 통계
        
        Returns:
            통계 정보
        """
        if self.hospitals_df is None or len(self.hospitals_df) == 0:
            return {}
        
        # 구 기준 병원 수
        address_col = [col for col in self.hospitals_df.columns 
                      if '주소' in col or '소재' in col][0]
        
        district_counts = {}
        for address in self.hospitals_df[address_col]:
            if pd.notna(address):
                parts = str(address).split()
                if parts:
                    district = parts[0]
                    district_counts[district] = district_counts.get(district, 0) + 1
        
        return {
            'total_hospitals': len(self.hospitals_df),
            'districts': district_counts,
            'top_districts': sorted(
                district_counts.items(),
                key=lambda x: x[1],
                reverse=True
            )[:10]
        }
    
    def format_hospital_info(self, hospital: Dict[str, Any]) -> str:
        """
        병원 정보 포맷팅
        
        Args:
            hospital: 병원 정보 딕셔너리
            
        Returns:
            포맷된 문자열
        """
        info = f"""
🏥 {hospital.get('name', 'Unknown')}
━━━━━━━━━━━━━━━━━━━━━━━━━━━━
📍 주소: {hospital.get('address', 'Unknown')}
📞 전화: {hospital.get('phone', 'Unknown')}
상태: {hospital.get('status', 'Unknown')}
영업형태: {hospital.get('business_type', 'Unknown')}
"""
        return info
    
    def handle_hospital_question(self, query: str) -> Dict[str, Any]:
        """
        병원 관련 질문 처리 메인 함수
        
        Args:
            query: 사용자 질문
            
        Returns:
            처리 결과 딕셔너리
        """
        print(f"\n[병원 질문 처리] {query}")
        print("-" * 60)
        
        result = {
            'question': query,
            'question_type': 'B',
            'timestamp': datetime.now().isoformat(),
            'hospitals': [],
            'statistics': {},
            'response': ''
        }
        
        # 질문 분석 및 검색 수행
        query_lower = query.lower()
        
        # 1. 특정 병원명으로 검색
        if any(keyword in query for keyword in ['병원', '수의사', '진료소']):
            # 병원명 추출 시도
            import re
            hospital_name_match = re.search(r'([가-힣\w]+)\s*(병원|수의사|진료소)', query)
            
            if hospital_name_match:
                hospital_name = hospital_name_match.group(1)
                print(f"병원명 검색: {hospital_name}")
                hospitals = self.search_by_name(hospital_name)
                result['hospitals'] = hospitals
            else:
                # 지역명으로 검색
                district_match = re.search(r'(\w+구)', query)
                if district_match:
                    district = district_match.group(1)
                    print(f"지역 검색: {district}")
                    hospitals = self.get_nearby_hospitals(district, limit=10)
                    result['hospitals'] = hospitals
        
        # 2. 지역별 검색
        elif any(keyword in query for keyword in ['근처', '주변', '지역', '구', '동']):
            import re
            location_match = re.search(r'(\w+구)', query)
            
            if location_match:
                location = location_match.group(1)
                print(f"지역 검색: {location}")
                hospitals = self.get_nearby_hospitals(location, limit=10)
                result['hospitals'] = hospitals
            else:
                # 전체 통계 반환
                stats = self.get_statistics()
                result['statistics'] = stats
        
        # 3. 병원 정보 요청
        elif any(keyword in query for keyword in ['정보', '목록', '찾기', '검색']):
            stats = self.get_statistics()
            result['statistics'] = stats
            result['hospitals'] = self._get_top_hospitals(5)
        
        # 응답 생성
        response_lines = []
        
        if result['hospitals']:
            response_lines.append(f"🔍 검색 결과: {len(result['hospitals'])}개 병원 발견\n")
            for i, hospital in enumerate(result['hospitals'][:10], 1):
                response_lines.append(f"{i}. {self.format_hospital_info(hospital)}")
        
        if result['statistics']:
            response_lines.append("\n📊 병원 통계:")
            response_lines.append(f"총 병원 수: {result['statistics']['total_hospitals']}")
            response_lines.append("\n구별 병원 수 (상위 10개):")
            for district, count in result['statistics']['top_districts']:
                response_lines.append(f"  • {district}: {count}개")
        
        if not result['hospitals'] and not result['statistics']:
            response_lines.append("검색 결과가 없습니다. 다른 검색 조건을 시도해주세요.")
        
        result['response'] = "\n".join(response_lines)
        
        return result
    
    def _get_top_hospitals(self, limit: int = 5) -> List[Dict[str, Any]]:
        """상위 병원 정보 조회"""
        if self.hospitals_df is None or len(self.hospitals_df) == 0:
            return []
        
        address_col = [col for col in self.hospitals_df.columns 
                      if '주소' in col or '소재' in col][0]
        name_col = [col for col in self.hospitals_df.columns 
                   if '사업장' in col or '병원' in col or '명' in col][0]
        
        hospitals = []
        for idx, row in self.hospitals_df.head(limit).iterrows():
            hospital = {
                'name': row.get(name_col, 'Unknown'),
                'address': row.get(address_col, 'Unknown'),
                'phone': row.get('전화번호', 'Unknown'),
                'status': row.get('허가상태', 'Unknown'),
                'business_type': row.get('영업형태', 'Unknown'),
            }
            hospitals.append(hospital)
        
        return hospitals

