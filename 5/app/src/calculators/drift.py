def quality_schedule(years:int,recall:float,fpr:float,start_year:int=3):
    if fpr*3>1: raise ValueError('Stress FPR exceeds 1')
    return tuple((recall,fpr) if y<start_year else (.6,3*fpr) for y in range(1,years+1))
